# How equity-desk works

This note explains, without code, where every number on the screen comes from.
If you can read an income statement you can follow it.
[WORKED_EXAMPLE.md](WORKED_EXAMPLE.md) follows one company, Coca-Cola in
fiscal 2025, through every step below with the arithmetic written out.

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

**What is stored for each company.** All 100 companies have their XBRL
figures, so the statements, ratios and screener columns cover all of them,
and the text of each company's latest 10-K and 10-Q is in the filing
library. Ten years of daily prices (from December 2016, or from the first
trading day for the nine companies listed since) are stored for all 100
companies too, plus two ETFs (SPY and QQQ) and two crypto pairs (Bitcoin and
Ether, about three years): 104 series and 250,997 daily rows. So the chart, P/E, EV/EBIT,
free cash flow yield, the beta and the comparison of the DCF with the share
price exist for every company whose filings give the other inputs. When a
figure is still missing, for example an EV/EBIT for a bank that tags no
operating income, the app says "not available"; it does not make up a
number. Each company's page starts with one line listing what is stored for
it.

The prices come from Yahoo's public chart page, downloaded at no more than
two requests a second and kept on disk with the date they were fetched, so
running the download again reads the saved copy instead of asking Yahoo.
Every series is checked for gaps (more than four calendar days without a
trading day), one-day jumps above 40% that no split explains, and splits.
Across the 102 stock and fund series that found 41 splits in 25 companies
and seven jumps (AppLovin once, Carvana once in 2020 and five times in 2022
and 2023), and no gaps. The checks only flag; a stored price is never changed.

The download asked Yahoo for ten years (it used to ask for five). The extra
five years are there for the backtest in section 9: a beta needs the 60
monthly returns before a filing, and the debt weight the share price on the
filing day. The longer download was cut at the last day the five-year files
had (21 December 2026 for seven series, 23 December for the other 95), so the
latest close behind every valuation in this guide did not move; the cut date
is written next to each file in the list of downloaded files
(`data/extract/manifest.json`, "until"), and rebuilding from the saved
responses cuts at the same date.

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

1. **Annual reports only.** Facts from 10-Q quarterly reports are left out of the yearly table (they feed the trailing twelve months of section 3).
2. **Full years only.** A revenue or cash-flow figure must cover 350 to 380 days.
   (Some companies use 52- or 53-week years, so a year is 364 or 371 days.)
   Balance-sheet figures must be measured on a year-end date.
3. **The latest filing wins.** If a later 10-K shows a different figure for the
   same year (a restatement), the later one is used. The older value is not
   thrown away; it stays in a history table with its accession number.
4. **First matching tag wins.** Companies do not all use the same tag. The
   concept dictionary lists, for each of 28 concepts, the acceptable tags in
   order of preference. 25 are core lines that every company's statements have
   a place for; 3 are bank lines (net interest income, the provision for
   credit losses and loans, explained below). Apple, for example, reported revenue as `SalesRevenueNet`
   until 2018 and as `RevenueFromContractWithCustomerExcludingAssessedTax` after.

5. **A few figures may be derived, and say so.** Some companies leave out a
   total that can be worked out exactly from other lines they do report:

   | Concept | Worked out as | Example |
   |---|---|---|
   | Total liabilities | Total liabilities and equity - total equity - redeemable equity | Coca-Cola FY2024 shows no total liabilities line: 100,549 - 26,372 = $74,177m |
   | SG&A | Selling and marketing + general and administrative | Microsoft FY2024: 24,456 + 7,609 = $32,065m |
   | Short-term debt | Current part of long-term debt + short-term borrowings (or commercial paper + other short-term borrowings) | Coca-Cola FY2025: 1,822 + 1,495 + 56 = $3,373m |
   | Provision for credit losses | Loans + unfunded lending commitments + held-to-maturity securities + other assets, each part the bank tags | Citigroup FY2025: 9,497 + 202 + 12 + 467 = $10,178m, the four lines its income statement prints |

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
   in different ways. The provision for credit losses agrees in 15 of 17
   (explained below).

**Banks and brokers: why their revenue is defined differently.** A shop's
revenue is what customers paid it, and its first cost is what the goods cost
(cost of revenue); revenue minus that cost is gross profit. A bank does not
work like that. Most of what it earns is interest on the loans and bonds it
holds, and its biggest cost is the interest it pays on the deposits and
borrowings that fund them. So a bank reports **net revenue**: its fees,
commissions and trading income, plus **net interest income** (interest
earned minus interest paid). Goldman Sachs's FY2025 income statement (10-K
page 138) shows it line by line, in $ millions:

| Line | FY2025 |
|---|---|
| Non-interest revenues (advice, asset management, commissions, trading) | 44,724 |
| Interest income | 80,373 |
| Interest expense | 66,814 |
| Net interest income: 80,373 - 66,814 | 13,559 |
| Total net revenues: 44,724 + 13,559 | 58,283 |
| Provision for credit losses | (1,113) |
| Net earnings | 17,176 |

Net revenue is the bank's comparable top line: the figure analysts compare
banks on, and the one their margins are measured against. In
XBRL it is tagged `RevenuesNetOfInterestExpense`. Goldman Sachs, Morgan
Stanley and Wells Fargo use only that tag for their top line, so until it was
added their revenue and every margin read "not available". The dictionary
now tries `Revenues` first, then `RevenuesNetOfInterestExpense`, then the
"revenue from contracts with customers" tags most other companies use. The
order matters: American Express and Interactive Brokers tag both net revenue
and a contract-revenue figure that holds only part of their fee income, and
reading that figure first made Interactive Brokers' net margin look like 179% in
FY2025 (net income larger than "revenue").

Two consequences follow:

- **Gross margin stays "not available" for a bank.** Interest expense, the
  bank's main cost, is already taken out of net revenue, and there is no
  cost of goods to subtract. A "gross margin" of net revenue over itself
  would read 100% and mean nothing, so the app does not compute one; the
  test suite checks that every company-year whose revenue is net of interest
  expense has no gross margin.
- **Net margin works.** Net income over net revenue compares like with
  like: Goldman Sachs earned 17,176 / 58,283 = 29.5% of its net revenue in
  FY2025.

The two bank lines are shown on the income statement only where a filing
reports them, because an industrial company has nothing to report there:

- **Net interest income** (`InterestIncomeExpenseNet`, the only tag any
  company in the universe uses for it). Reported by 12 companies on their
  latest year, 11 of them in finance.
- **Provision for credit losses**: what the bank set aside in the year for
  loans and other money it is owed that it expects will not be repaid. It is
  a cost of lending, and it is negative when the bank releases reserves it no
  longer needs (Goldman Sachs above). Its rule is explained next.
- **Loans** (loans and financing receivables before the allowance for
  losses): what borrowers owe the bank. It is a balance-sheet figure, and it
  is needed for the provision-to-loans ratio of section 3. Reported by 14
  companies on their latest year, 8 of them in finance; Wells Fargo and
  American Express tag only loan classes, not a total, so theirs is not
  available.

**One rule for the provision for credit losses.** Banks set money aside for
four kinds of things that may not be repaid: loans, promises to lend that a
customer has not drawn yet (unfunded lending commitments), bonds the bank
plans to hold until they mature (held-to-maturity securities), and other
amounts it is owed. Some banks tag the total; others tag only the parts.
The rule is the same for every company:

1. If the company tags the total (`ProvisionForLoanLeaseAndOtherLosses`), use
   it. JPMorgan, Wells Fargo, Goldman Sachs and BNY do.
2. Otherwise add up the parts it tags, one tag per kind, and mark the sum as
   derived, with the tags named in its formula.
3. If a kind the company tags in some year is missing in another year, that
   year's total is "not available", because a sum without one of its usual
   parts would be too small without saying so.
4. A company that tags only one part (American Express and Capital One tag
   only the loans part, which is their whole provision) is shown that part as
   reported, not as derived.

Citigroup shows why every part matters. Its FY2025 income statement (10-K,
accession 0000831001-26-000011, page 134) prints four lines, in $ millions:

| Part | FY2025 |
|---|---|
| Credit losses on loans | 9,497 |
| Unfunded lending commitments | 202 |
| Held-to-maturity securities | 12 |
| Other assets | 467 |
| Provision for credit losses: 9,497 + 202 + 12 + 467 | 10,178 |

(Citigroup's own subtotal of 10,265 also includes 87 of policyholder
benefits, which is insurance, not credit losses.) The other-assets line is
tagged with a name Citigroup made up itself (an "extension" tag); the SEC's
summary file of company facts holds only the standard tags, so it leaves that
line out. The fetch step therefore reads that one line from the 10-K's own
inline XBRL (the tagged HTML document). Without it the 2025 total was 9,711,
short by 467. A 10-K prints three years, so the latest one gives 2023 to
2025; for the years before, the fetch reads Citigroup's earlier 10-Ks the
same way, newest first, until every year that has parts but no tagged total
is covered, taking each year from the newest 10-K that prints it (as for
every other figure). The FY2024, FY2023, FY2022 and FY2021 10-Ks add 2022,
2021, 2020 and 2019:

| Year | Loans | Commitments | HTM securities | Other assets | Provision | Printed total less policyholder benefits |
|---|---|---|---|---|---|---|
| 2022 | 4,745 | 291 | 33 | 76 | 5,145 | 5,239 - 94 |
| 2021 | -3,103 | -788 | -3 | 0 | -3,894 | -3,778 - 116 |
| 2020 | 15,922 | 1,446 | 7 | 7 | 17,382 | 17,495 - 113 |
| 2019 | 8,218 | 92 | 0 | 0 | 8,310 | 8,383 - 73 |

(A dash in the printed table is tagged as zero.) Its 2016 to 2018 figure is
the tagged total.

The twelve finance filers that report a provision, FY2025, checked in
`tests/test_provision_rule.py` against the page that prints it ($ millions):

| Filer | FY2025 | How it is read | Where it is printed |
|---|---|---|---|
| JPMorgan Chase | 14,212 | tagged total | income statement, p. 165 |
| Bank of America | 5,675 | loans 5,595 + commitments 80 | income statement, p. 91 |
| Citigroup | 10,178 | loans 9,497 + commitments 202 + securities 12 + other assets 467 | income statement, p. 134 |
| Goldman Sachs | (1,113) | tagged total | income statement, p. 138 |
| Morgan Stanley | 349 | loans 230 + commitments 119 | income statement, p. 80 |
| Capital One | 20,655 | loans tag, the whole provision | income statement, p. 145 |
| American Express | 5,256 | loans tag, the whole provision | income statement, p. 92 |
| Welltower | (9.4) | loans tag | income statement, p. 85 |
| Schwab | 15 | loans part | allowance note, p. 82 (inside other revenue) |
| Berkshire Hathaway | 385 | loans tag | Note 7, p. K-83 |
| Wells Fargo, BNY | 3,658; (32) | tagged total | income statement in Exhibit 13 (stored in the library) |

The test names each page and accession in its comments; the evaluation suite
recomputes every provision from the raw SEC rows by the same four steps (161
checks, all pass). Where a bank tags both the total and the parts, the parts
add up to within 1% of the total in 15 of 17 company-years, which is why the
total comes first: in the two others (Goldman Sachs 2024, 1,304 against
1,348; JPMorgan 2023, 9,098 against 9,320) the total includes an amount none
of the parts covers.

These tags were not guessed: they come from a scan of the full company
facts of the 24 finance, insurance and real-estate companies, and
`python -m equity_desk.fetch --retrim` rebuilt the stored extract from the
downloaded files without a new download.

**How often rules 3 and 4 matter.** `python -m equity_desk.xbrl_normalise`
counts both on the committed extract. Tag changes are common: 41 of the 100
companies filed revenue under more than one tag over the years. Changed
figures are common too: for 2,045 of 31,180 company-concept-years (6.6%) the
latest 10-K shows a different number from the one first filed. 1,423 of them move by
less than 5%. Some are large and have a plain reason: after
Amazon's 20-for-1 split in 2022, its FY2021 diluted share count went from
515m to 10,296m, because every earlier share count is restated for a split.
That is why the latest filing wins: all years of a series are then on the
same basis.

**Seeing when and why a figure changed.** Using the latest number is right
for comparing years, but a reader should still be able to see that a number
was changed and by which filing. A table called `revisions` (a dbt model,
`src/equity_desk/dbt/models/marts/revisions.sql`) does this from the history
table. For each company, line and fiscal year it holds:

- the first value filed and the 10-K that filed it (accession number and
  date), under the same XBRL tag as the value used today;
- the latest value and its 10-K;
- how many 10-Ks reported that figure (usually three, since a 10-K repeats
  two earlier years);
- the change, latest minus first, in dollars (or shares) and in percent;
- what kind of change it is: unchanged, a stock split, or another revision.

A **stock split** gives every shareholder more shares, so a company restates
its earlier share counts and earnings per share to stay comparable: after a
3-for-1 split each old share count is multiplied by 3 and each old EPS divided
by 3. Nothing about the business changed. A change counts as a split only on
the two per-share lines (diluted EPS and the diluted share count), and only
when the ratio between the two values is one of:

1. a split the price data records (the price feed lists split dates; here,
   Walmart's 3-for-1 of February 2024), dated between the two filings;
2. a whole number from 2 to 50, or one over it for a reverse split (GE's
   1-for-8 in 2021 turned 8,724m shares into 1,091m). The limit of 50 keeps
   out typing errors: McDonald's FY2021 share count of 751,800,000 was later
   tagged as 751.8, a factor of a million, which is an error, not a split;
3. for EPS only, the same year's share-count split, when the gap is just the
   rounding of two numbers printed to the cent. NVIDIA's FY2023 EPS of $1.74
   became $0.17 after its 10-for-1 split: 1.74 / 10 = 0.174, printed as 0.17,
   which is 10.24 times smaller rather than exactly 10.

Every other change is an **other revision**: a restatement for a new
accounting rule, a business moved to discontinued operations, a corrected
mistake. Two examples, both checked by hand against the printed 10-Ks in
`tests/test_revisions.py`:

| | First filed | Latest | Change | Kind |
|---|---|---|---|---|
| Microsoft FY2017 net income | $21,204m, FY2017 10-K (0001564590-17-014900), page 49 | $25,489m, FY2019 10-K (0001564590-19-027952), page 51 | +$4,285m (+20.2%) | other: Microsoft adopted the new revenue standard in its FY2018 10-K "using the full retrospective method, which required us to restate each prior reporting period presented" |
| Walmart FY2023 diluted EPS | $4.27, FY2023 10-K (0000104169-23-000020), page 54 | $1.42, FY2025 10-K (0000104169-25-000021), page 53 | -$2.85 (-66.7%) | stock split, 3-for-1 (4.27 / 3 = 1.4233, printed 1.42) |
| Walmart FY2023 diluted shares | 2,734m, same 10-K, page 54 | 8,202m, same 10-K, page 53 | +5,468m (+200%) | stock split, 3-for-1 (2,734 x 3 = 8,202) |

Across the 100 companies, 2,045 of the 31,180 reported figures changed: 78
are split effects and 1,967 other revisions. The dbt build checks the table
with 13 rules, among them one row per company, line and year, a known ticker
for every row, and change = latest - first on every row.

In the app:

- **Company view.** A revised figure in the statements has a small marker
  after it: "split" for a split, "rev" for anything else. Hovering it gives
  the first and latest value and both filings; pressing it opens a step
  chart of the value at each filing date (the line stays flat until a filing
  changes it) and a table of every 10-K that reported it, each linked to the
  filing on EDGAR. Revisions mostly hit older years (a 10-K restates the
  years it repeats), so the statements can show the last 3, 5 or 10 years;
  Microsoft's FY2017 net income is marked once 10 years are shown.
- **Revisions tab.** Every revised figure of every company, largest
  percentage change first, with a switch between split effects and other
  revisions, so the biggest restatements in the universe are one click
  away. A ticker opens that company.

If no acceptable tag exists and no derivation applies, the concept is
**missing** for that year. It shows
as "not available". It is never guessed, averaged or set to zero. Example:
Johnson & Johnson's income statement has no "operating income" line, so J&J's
operating margin and EV/EBIT read "not available".

**Fiscal year names.** A fiscal year is named after the calendar year it ends in:
Apple's year to 28 September 2024 is FY2024; Walmart's year to 31 January 2025 is
FY2025, which is also what Walmart calls it.

### Revenue by segment: what the company sells and where

The first page of an equity research note says what the company sells and
where it sells it. A 10-K answers that in three tables:

- **Business segments.** The parts the managers run and judge separately
  (accounting standard ASC 280): Microsoft's Productivity and Business
  Processes, Intelligent Cloud and More Personal Computing; Apple's five
  regions (Americas, Europe, Greater China, Japan, Rest of Asia Pacific).
- **Products and services.** Revenue by what is sold: Apple's iPhone, Mac,
  iPad, Wearables and Services.
- **Geography.** Revenue by where the customer is: Apple's United States,
  China and other countries.

In the XBRL file each part is the revenue fact with a label attached that
says which part it is: an *axis* (StatementBusinessSegmentsAxis,
ProductOrServiceAxis or StatementGeographicalAxis) and a *member* on it
(IPhoneMember). The SEC's company facts file keeps only facts about the
company as a whole, so, as with the share classes, every part is dropped.
`segments.py` reads them from each 10-K's own XBRL file (every 10-K filed
since 2019: 778 for the 100 companies; Airbnb's first, from 2021, has no
XBRL instance), together with two smaller files that come with it: the
*presentation* file, which says which members each table of the 10-K shows,
and the *label* file, which gives each member the name the table prints.

**One split per axis.** An axis can hold two splits of the same revenue.
Apple's income statement splits net sales into Products and Services; its
revenue note splits them into iPhone, Mac, iPad, Wearables and Services. Both
use the product axis, so adding up every member would count Services twice
and the total would be far above revenue. The presentation file says which
members sit in which table, so the rule is: for each axis, take the table
whose members have the most revenue figures for the filing's year (5 beats
2). The other split is stored, marked "member of another breakdown", and not
added.

**Subtotals in a flat list.** Some product and country tables print a
subtotal beside its parts in one list. Meta's geography table has US &
Canada $78,866m, Europe $46,569m, Asia Pacific $53,817m, Rest of World
$21,714m, and also the United States $74,780m, which is inside US & Canada.
All five add up to $275,746m, well above revenue of $200,966m. When a product
or country list adds up to more than 0.5% above the filing's own revenue,
the rule keeps the largest set of its members that adds up to that revenue
within 0.1%: here the four regions, exactly $200,966m; the United States is
stored as a memo line. Business segments never get this treatment: by the
standard they do not overlap, so segments that add up to more than revenue
mean something else (below).

**Eliminations and corporate.** A segment can sell to another segment. Say
a parts division sells $10m of components to the assembly division, which
sells the finished goods to customers for $100m. The two segments report
$10m and $100m of revenue, $110m in all, but the company as a whole sold
only $100m to anyone outside it. The $10m is removed in the reconciliation
as an **intersegment elimination**, a negative line. Other lines sit between
the segments and the total as **corporate** or **all other** items: small
businesses that are not a reportable segment, hedging gains booked at head
office. Disney's FY2025: Entertainment $42,466m + Experiences $36,156m +
Sports $17,672m = $96,294m, less eliminations of $1,869m = $94,425m, its
revenue exactly. The app draws eliminations below zero and corporate items
hatched, because neither is a segment.

**Does it add up?** The `segment_revenue` mart adds each axis up for every
year and compares it with the consolidated revenue the rest of the app uses.
When the segments alone are within 0.5% of revenue, there is nothing to
explain (Apple's five product lines for FY2025: $209,586m + $33,708m +
$28,023m + $35,686m + $109,158m = $416,161m, its net sales; Microsoft's
three segments: $120,810m + $106,265m + $54,649m = $281,724m). Otherwise the
row names the reason:

- *eliminations*, *corporate*, or both: those lines close the difference to
  within 0.5% (Disney above);
- *not exhaustive*: the parts add up to less than revenue. Many companies tag
  only some regions (Union Pacific tags Mexico, 12% of revenue, and nothing
  else) or only their largest drugs, or leave a reconciling line untagged
  (Caterpillar's FY2025 parts leave $5,339m, 7.9% of revenue, unexplained);
- *exceeds revenue*: the parts add up to more. Usually segment revenue
  before intersegment sales are removed, with the removal not tagged
  (UnitedHealth's four segments add up to $621,003m against revenue of
  $447,567m: Optum sells heavily to UnitedHealthcare);
- *no consolidated revenue*: the year has no stored revenue (7 old years).

The gap is never forced to zero: an axis that does not add up is shown as
it is, with the gap drawn as a line on the chart.

**Restated years.** Companies reorganise. Microsoft moved products between
its segments in fiscal 2025 and its FY2025 10-K restated fiscal 2024:
Intelligent Cloud's FY2024 revenue was $105,362m in the FY2024 10-K and
$87,464m after the move. Each 10-K prints three years, so a year can be in
three filings. As with every other figure, the latest 10-K that prints a
year wins, so FY2024 reads $87,464m, and the growth to FY2025 ($106,265m) is
21.5%, measured on the same basis. The old figure stays in the warehouse
table (raw.segment_facts) as history, with its accession.

**Growth and share.** Each part's share is its revenue over the
consolidated revenue (iPhone: $209,586m / $416,161m = 50.4% in FY2025). Its
growth compares it with the same part a year earlier, taken from the same
10-K where it prints that year, so a restated year is compared with its own
restated past. A part is followed by its name as well as its XBRL member,
because companies rename members without changing what the table prints
(Johnson & Johnson's Europe moved from one standard member to another) and
reword names without changing the member (Microsoft's "LinkedIn
Corporation" became "LinkedIn").

**On the Company view** the Segments card has a switch for the axis (only
the ones the company tags), a stacked bar per year (up to six parts, else the
five largest and "All other"), consolidated revenue as a diamond, the gap as
a dotted line when it is not zero, a table of the latest year's parts with
their share, growth, XBRL tag and accession, and a 'Show data' table.

**How it is checked.** `tests/test_segments.py` works Apple's and
Microsoft's figures above by hand from their 10-Ks, and runs the parser on a
small made-up XBRL file with two axes and an elimination. dbt schema tests
hold one row per company, axis and year, the axis and reason vocabularies,
and the rule that the segments are within 0.5% of revenue or the row names a
reason. The evaluation suite's `segments` family rebuilds every stored
figure from the files in the extract (112,570 checks, segment profit included), and the Company view
trace matches every number the card prints to its source.

### Exchange rates: did Japan shrink, or did the yen?

Eli Lilly's 10-K says revenue in Japan fell from $1,747.3m in 2022 to
$1,673.0m in 2023, down $74.3m. The 10-K adds up in dollars, but the
customers paid in yen, and in 2023 a dollar bought about 141 yen on average
against 131 the year before. The same yen turned into fewer dollars. Working it
through, the weaker yen took away $119.9m and sales in yen added $45.6m: the
business in Japan grew. The dollar figure alone cannot show that.

With the geography split chosen, the Segments card draws this for every
country it can: two bars per country, one for the exchange rate and one for
sales in local currency, which add up to the change in dollars.

**The rates.** The US Treasury publishes one exchange rate per currency at each
calendar quarter end (31 March, 30 June, 30 September, 31 December), which US
government agencies use in their own reports (`exchange_rates.py`). They are
in foreign currency per dollar: 156.61 means one dollar buys 156.61 yen, so
a *higher* number is a *weaker* yen.

**A year's average rate.** A company sells all year, so one day's rate will
not do. A year has four quarters and so five quarter ends around them: the day
before the year starts, the end of each of the first three quarters, and
the last day. The average of a quarter is taken as halfway between the rate
at its start and at its end. Averaging the four quarters, the three middle
rates count twice as often as the first and the last:

> average = (first / 2 + second + third + fourth + last / 2) / 4

**A worked example: Eli Lilly in Japan, 2025.** Revenue went from $1,815m to
$2,132m, up $317m.

| Quarter end | Yen per dollar | | Quarter end | Yen per dollar |
|---|---|---|---|---|
| 2023-12-31 | 141.47 | | 2024-12-31 | 156.85 |
| 2024-03-31 | 151.34 | | 2025-03-31 | 149.36 |
| 2024-06-30 | 160.63 | | 2025-06-30 | 144.30 |
| 2024-09-30 | 142.47 | | 2025-09-30 | 148.00 |
| 2024-12-31 | 156.85 | | 2025-12-31 | 156.61 |
| **2024 average** | **150.90** | | **2025 average** | **149.60** |

1. Sales in yen: $1,815m x 150.90 = 273,884m yen, then $2,132m x 149.5975 =
   318,942m yen.
2. The growth in yen, turned into dollars at the *old* rate:
   (318,942 - 273,884) / 150.90 = **$298.6m**. This is what the change would
   have been had the yen not moved: the local-currency effect.
3. The rest, $317m - $298.6m = **$18.4m**, is the exchange rate. The yen was a
   little stronger in 2025, so it helped.

A simpler case to check the idea: sales are 90,000 yen in both years, and a
dollar goes from 90 yen to 100, so a yen is worth 10% less. Dollar revenue
falls from $1,000 to $900, sales in yen are flat, and the whole -$100 is the
exchange rate.

**When it is not available.** The split needs one country with one currency.
Which currency belongs to which line is a list written by hand
(`data/reference/country_currencies.csv`), read by the tag in the 10-K and not
by the printed name, because AMD's 10-K for fiscal 2024 prints "Japan" next to
the tag for Europe. Everything else says why it has no split:

- Europe, EMEA, Asia Pacific and "other countries" mix many currencies;
- the United States has no exchange rate to the dollar;
- a line can cover more than its name: Apple's China includes Hong Kong and
  Taiwan by its own note, so it has three currencies;
- a country that is not in the list is never given a guessed currency;
- the first stored year has no year before to compare with.

Two more rules cover rarer cases. **Amended rates:** when a currency moves 10%
or more, the Treasury publishes a second rate for the same quarter with a
later start date. It counts from that date on, not before. AMD's quarter
that ended on 25 June 2022 reads 134.46 yen, the amendment of 15 June, and not
the 121.61 of 31 March. **A country that changes its currency:** Croatia took
the euro on 1 January 2023. Sales in kuna and in euros cannot be subtracted, so
2022 to 2023 is not split, and 2023 to 2024 is split in euros. (No stored 10-K
has a Croatia line yet, so this rule is tested on a made-up company.)

**What it does not say.** This is arithmetic on published rates. It assumes
every sale was made in the country's own currency. A company that prices in
dollars, or that protected itself with currency contracts (*hedges*), felt
less of the move than the bar shows. So it is not the "constant currency"
growth a company prints itself, and the card says so. Four rates a year are
also coarse. A fiscal year that ends on 25 December reads the September rate,
as December's is not out yet, and one that ends in May reads March's. In 66 of
the 280 stored company-years at least one of the five rates is more than 45
days old. The hover lists all ten rates with their dates, so this can be seen.

**How it is checked.** `tests/test_currency_effects.py` works Lilly's and AMD's
Japan by hand and runs the toy case, the amendment, Croatia and every "not
available" reason. dbt schema tests hold the keys, positive rates, and the two
effects adding up to the change within $1. The evaluation suite works every
value out again from the raw files, and the Company view trace reads each bar,
hover and table cell back.

### Known on: which figure did a reader have that month?

A country's growth figure has two dates: the quarter it is about, and the day
it came out. A test that asks "what would I have decided in May 2024?" may
only use what was out in May 2024. Using a figure that came out later is
called **looking ahead**, and it makes any past test look better than it was.

GDP has a second trap: it is **revised**. Statistical offices publish a first
estimate and change it as more data come in. FRED, the database of the Federal
Reserve Bank of St. Louis, keeps every version with the days on which it was
the current one. These versions are called **vintages**.

**One example.** Sweden's growth in the first quarter of 2024
(`NAEXKP01SEQ657S`), from the stored file:

| Known from | Until | Growth on the quarter before |
|---|---|---|
| 15 May 2024 | 16 June 2024 | -0.09% |
| 17 June 2024 | 14 August 2024 | +0.71% |
| (17 more versions) | | |
| 15 December 2026 | today | +3.07% |

So in the table `macro_monthly`:

- the row of **April 2024** shows the fourth quarter of 2023: the first quarter
  had ended, but nobody had its figure;
- the row of **May 2024** shows -0.09%, known on 15 May;
- the row of **June 2024** shows +0.71%, known on 17 June.

No row of 2024 shows +3.07%, although that is what FRED prints today for the
same quarter. A shrinking economy and a fast-growing one are different
inputs to a decision. This is not rare: of the 1,423 GDP figures in the table,
1,035 differ from today's figure for the same quarter by more than 0.1 points.

**Where there is no vintage.** The OECD's own data service gives today's
figures only. There the known date is the end of the period plus a stated
number of days: 15 for rates, 48 for inflation, 110 for GDP, 7 for exchange
rates. Japan's inflation for October 2026 is so dated 31 October + 48 days = 18
December 2026. The column `known_basis` says which of the two a date is. One
more case uses the lag: FRED stopped copying some countries' rates for a
time and added the missing months years later. A monthly average of market
rates was public all along, so it takes the lag; GDP and inflation do not get
this, because a late copy may already hold a revised figure.

**Too old is not available.** A figure is shown only up to an age: 2 months
for rates, 3 for monthly inflation, 5 for quarterly inflation, 6 for GDP. The
UK 3-month rate ends in February 2026. The rows of March and April still show
it, as the newest known; from May the row says "not available" and why. It is
never carried on as if nothing had changed.

**One basis for exchange rates.** The Federal Reserve prints some rates as
foreign currency per dollar and others the other way round. The table holds US
dollars per unit for all. On 24 December 2026 a dollar was 161.83 yen, so a
yen is 1 / 161.83 = 0.0061793 dollars. The euro is printed as 1.0711 dollars and
stays as it is. As a check, the rates at 46 quarter ends are set against the
Treasury's own (`macro_fx_check`): 407 of 414 agree within 1%, and docs/DATA.md
lists the other seven.

**On screen.** The Countries block in the DCF card's Rates section takes the
newest month and draws each country's 3-month and 10-year rate less the US rate
of the same month. Japan's 10-year yield of 2.64% less 4.97% is -2.33 points. A
difference is drawn only when both rates are about the same month. There is no
2-year bar, because FRED has a current 2-year government yield for the United
States only.

Two series stand in for another, and the block says so. For the euro area's
3-month rate Germany's series is used: both are Euribor, the rate euro banks
lend to each other at, and equal to the last digit in all 155 months compared.
For its 10-year yield Germany's would be wrong (a German bond pays less than
the average euro country's, up to 1.5 points less), so the OECD's own euro
area average continues the series.

### Segment profit: which business earns the money

A company's margin is an average. Microsoft's operating margin for fiscal
2025 was 45.6%, but no part of Microsoft earned 45.6%:

| Fiscal 2025, US$ millions | Revenue | Operating income | Margin | Share of revenue | Share of profit |
|---|---|---|---|---|---|
| Productivity and Business Processes | 120,810 | 69,773 | 57.8% | 42.9% | 54.3% |
| Intelligent Cloud | 106,265 | 44,589 | 42.0% | 37.7% | 34.7% |
| More Personal Computing | 54,649 | 14,166 | 25.9% | 19.4% | 11.0% |
| Total | 281,724 | 128,528 | 45.6% | 100% | 100% |

- Margin = operating income / revenue: 69,773 / 120,810 = 57.8%.
- Share of profit = 69,773 / 128,528 = 54.3%. That is above its 42.9% share
  of revenue, so this segment earns more on each dollar than the average one.

Analysts care because a dollar of growth in the first row is worth more than
a dollar in the third. A sum-of-the-parts valuation puts a separate multiple
on each row.

**From the segments to the company.** Head office costs belong to no segment.
Apple's five regions earned $72,480m + $47,739m + $26,917m + $13,955m +
$14,586m = $175,677m in fiscal 2025. Its segment table has a Corporate
column with research and development ($34,550m) and general and
administrative costs ($8,077m), $42,627m together. $175,677m - $42,627m =
$133,050m, the operating income on its income statement. Lines like Corporate
are **reconciling items**, and the card's table keeps each by name. They get no
margin and no share, because they are not businesses.

This is also why the dashed whole-company line can lie under every segment's
line for Apple (32.0% against 40.6% to 48.6%): the company pays the corporate
costs, the regions do not. Microsoft divides its corporate costs among its
segments, so its line runs between them. The two companies' segment margins
are therefore not on the same footing.

**Which profit.** The accounting rule (ASC 280) lets a company report the
measure its managers use. The program looks for operating income, then income
before tax (most banks), then net income (Procter & Gamble), and takes the one
the most segments have, operating income on a tie. The hover and the table name
it. Gross profit and home-made measures such as adjusted EBITDA are not read,
since there is no official total to check them against.

**Subtotals and memo lines.** UnitedHealth tags Optum Health (-$278m), Optum
Insight ($2,624m), Optum Rx ($7,193m) and also Total Optum ($9,539m), which is
those three added up. Counting all four would double Optum. A line that equals
the sum of two or more others, in every year they share, is stored as a
subtotal and not counted. The reconciling side has the same problem:
Coca-Cola tags $15,578m on a "reconciling items" label, which is its five
segments added up. When all the reconciling lines do not bring the segments
to the company's figure, the largest set of them that does (within 0.1%) is
counted.

**When it does not add up.** The `segment_profit` mart puts the gap and a reason
on every row:

- *reconciling items*: the named lines close it (Apple above);
- *untagged costs*: the segments add up to more than the company, because the
  costs in between carry other tags. Oracle's FY2026 segments add up to
  $38,018m against $20,606m;
- *untagged income*: they add up to less. Berkshire's investment gains sit
  outside its segments;
- *sign as tagged*: AMD tags its $4,007m of unallocated costs as a positive
  number. $3,603m + $2,855m + $1,243m - $4,007m = $3,694m, its operating
  income, but only when the line is subtracted. The app shows it as filed
  and says so;
- *no consolidated figure*: TJX and GE tag no total for the measure.

**On the Company view** the block sits under the revenue split. The margin
chart has a line per segment (the six largest) in the colour of its revenue
bars. A margin beyond 100% either way runs off the chart and is named in the
sentence: Meta's Reality Labs lost $19,193m on $2,207m of revenue in fiscal
2025, a margin of -869.6%. The second chart puts each segment's share of
revenue next to its share of profit. It is left out, with a note, when the
segments add up to a loss or one of them has no revenue in the split.

**How it is checked.** `tests/test_segments.py` works both tables above by
hand and parses a made-up filing with an elimination, a corporate line, a
subtotal and a memo line. The evaluation suite chooses the measure, subtotals
and reconciling items again with separate code. The view trace checks every
margin, share and table cell against the stored facts.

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

**Three ratios for banks.** A bank's margins say little (section 2), so three
more ratios are computed, for finance, insurance and real-estate companies
only (SIC codes 6000 to 6799):

| Ratio | Formula | What it tells you |
|---|---|---|
| Provision to average loans | Provision for credit losses / average of this year's and last year's loans | What share of its loans the bank expects to lose this year: the cost of its lending risk |
| Net interest income to average assets | Net interest income / average of this year's and last year's total assets | How much the bank earns on interest for each dollar on its balance sheet |
| Net interest margin | Net interest income / average interest-earning assets, read from the bank's own table | How much the bank earns on interest for each dollar it has lent or invested: the margin bank analysts quote |

Worked example, Citigroup FY2025 ($m, 10-K pages 134 and 136): loans were
694,488 at the end of 2024 and 752,230 at the end of 2025, so the average is
723,359, and 10,178 / 723,359 = **1.41%**. Net interest income was 59,792 and
total assets 2,352,945 and 2,657,202, an average of 2,505,073.5, so
59,792 / 2,505,073.5 = **2.39%**.

Banks usually quote a **net interest margin**: net interest income over
average *interest-earning* assets (loans, bonds, deposits at other banks:
the assets that earn interest, not buildings, goodwill or trading
derivatives). No company in the universe tags those average assets in XBRL,
so the second ratio uses all assets and reads lower. But every large bank
prints them, in a table called "average balances and interest rates" (or
"average balance sheet") in its 10-K, with one row per kind of asset: its
average balance over the year, the interest it earned and the yield. The
last asset row is the total, "Total interest-earning assets". The app reads
that row from the stored 10-K text (section 11) by a rule you can follow by
hand (`average_balances.py`):

1. Find the row labelled "Total interest-earning assets" or "Total earning
   assets" (footnote marks such as "(e)" ignored). Two brokers label it
   otherwise, and each label is a rule of its own: Goldman Sachs writes
   "Interest-earning assets" (no "Total"), and Morgan Stanley heads the
   asset rows "Interest earning assets" and closes them with a bare
   "Total" (only the first "Total" under that heading counts, so its
   liabilities' "Total" below is not read).
2. Above it, find the row of years that heads the table (for example
   "(Dollars in millions) | 2025 | 2024 | 2023"), and check that the table
   speaks of an "average balance" and says its unit ("in millions").
3. Work out which number is the balance. Most banks print, for each year,
   balance, interest and yield side by side, so the 2025 balance is the
   first number, 2024's the fourth, 2023's the seventh. Citigroup prints all
   three balances first, then all three interest figures, then the rates, so
   its balances are the first three numbers. Goldman Sachs prints three
   tables one under another (average balances, then interest, then rates),
   so its row holds only the balances, one per year; this shape is
   accepted only when the words "average balance" stand just above the row
   of years, so the interest table's "Interest-earning assets | $80,373"
   is never taken for a balance.
4. Keep the figure with the 10-K's accession number, the passage and the
   line as printed, marked as read from the table, not from XBRL.
5. Look for earlier years the first table does not show. Three banks print
   them apart, in one of two ways:
   - **A table of its own.** BNY prints 2025 and 2024 side by side, then a
     second table headed "Average balances and interest rates | 2023";
     Morgan Stanley does the same with a table headed "2023". A later
     table whose row passes steps 1 to 3 adds its years, but only if its
     latest year is the year just before the earliest one read so far
     (2023 after 2024), so a gap or a repeat adds nothing.
   - **A continued page.** JPMorgan prints 2025 on one page and 2024 and
     2023 on the next, under "(Table continued from previous page)", with
     the same rows in the same order but no row labels. With no label to
     find, the row is found by position: if the total is the 14th line with
     numbers on the first page, it is the 14th on the continued page. That
     only works when each line is one row, so the app checks it: every
     numbered line on both pages must hold three numbers per year, and the
     total it lands on must equal the sum of the rows above it. JPMorgan's
     consolidated table fails the check (its loan rate is printed on a line
     of its own), so it is not read; its U.S. and non-U.S. table, which ends
     in the same "Total interest-earning assets", passes: the 13 rows above
     add up to 3,537,567 for 2024 and 3,325,708 for 2023, and the
     consolidated page prints the same two numbers.

Citigroup's row reads "Total interest-earning assets | $2,426,751 |
$2,262,513 | $2,235,278 | $142,970 | ...", so for 2025:

- Net interest margin = 59,792 / 2,426,751 = **2.46%**, next to 2.39% on
  average total assets. Citigroup prints 2.47% "on a taxable equivalent
  basis": it adds $106m to net interest income for tax-free interest, and
  (59,792 + 106) / 2,426,751 = 2.468%.

The rule finds the table in 10 of the 24 finance filers' latest 10-Ks
(JPMorgan, Bank of America, Citigroup, Capital One, American Express,
Schwab, Wells Fargo, BNY, Goldman Sachs and Morgan Stanley).

**Going back to 2019.** A 10-K prints three years at most, so the latest
one alone gave each bank's margin only for 2023 to 2025, and the rise in
interest rates in 2022 and 2023 (the main event in bank margins this decade)
could not be seen. For those ten banks the app also stores their 10-Ks for
fiscal 2019 to 2022 (`python -m equity_desk.library --earlier`: 40 filings,
48 documents with Wells Fargo's and BNY's Exhibit 13, fetched through the
same rate-limited client, at most 4 requests in any one second), in a folder
of their own (`data/library/earlier`), so search and the Library tab still
show only the latest filings. The same rule reads them, with two additions
for Goldman Sachs's older layout, which prints "2021" above "2020 | 2019" and
each row's 2021 figure on one line and the two earlier years on the next:
year-only lines next to each other form one header whatever their length,
and a row's numbers may continue on up to two following lines that hold
nothing but numbers. A year can then be printed by up to three 10-Ks, and
the app keeps the **newest** 10-K's figure, as it does for every XBRL fact.
Two years differ between 10-Ks and are kept as "restated": Citigroup's
2020 ($2,026,060m in its 2020 10-K, $2,026,076m from its 2021 10-K on) and
JPMorgan's 2019 ($2,345,491m, then $2,345,279m). The result: 70 figures,
every year from 2019 to 2025 for all ten banks. The seven 10-Ks for fiscal
2019 that the rule cannot read (they print every number on a line of its
own, so the row of years sits more than 80 lines above the total) are
listed with that reason; each of their years is printed again by a later
10-K. A year no stored 10-K prints would be listed as "not available" with
what the rule said on each 10-K that should print it.

Two earlier years worked by hand:

- JPMorgan 2021. Page 295 of its 2022 10-K (the continued page of the U.S.
  and non-U.S. table, "2021 | 2020") prints total interest-earning assets
  of 3,215,942 and "net yield on interest-earning assets" of $52,741, 1.64%.
  Net interest income as filed was $52,311m, so the margin is
  52,311 / 3,215,942 = **1.63%**; adding the $430m taxable-equivalent
  adjustment gives 52,741 / 3,215,942 = 1.64%, as printed.
- Wells Fargo 2021. Table 3 on page 8 of its 2022 Annual Report (Exhibit
  13) prints total interest-earning assets of $1,762,664 and a margin of
  2.05% on $36,206m taxable-equivalent net interest income ($427m added).
  On the $35,779m filed: 35,779 / 1,762,664 = **2.03%**.

Both show what the earlier years add: JPMorgan's margin went from 1.63% in
2021 to 2.68% in 2023, Wells Fargo's from 2.03% to 3.03%, as rates rose. Wells Fargo and BNY do not print their discussion in the 10-K
itself: Item 7 says "see the Annual Report", which is filed with the 10-K as
Exhibit 13. The library therefore also stores that exhibit (section 11), and
when the 10-K's own text has no table the same rule is run on the exhibit;
the figure then names "Exhibit 13" and links to the exhibit's file. For the
seven banks every margin is within 0.02 points of the one they print once it
is put on the same basis (Bank of America's 1.99% becomes 2.01%, as printed,
after its $609m taxable-equivalent adjustment; Wells Fargo's 2025 2.62%
becomes 2.64% after its $303m: (47,484 + 303) / 1,812,031 = 2.637%). BNY
prints its margin on reported net interest income, 4,944 / 373,096 = 1.33%,
the same as the app (and 4,345 / 348,160 = 1.25% for 2023, from its table of
its own). JPMorgan's 2024 margin is 92,583 / 3,537,567 = 2.62% on reported
net interest income; adding the $477m taxable-equivalent adjustment its MD&A
states gives 93,060 / 3,537,567 = 2.63%, the net yield it prints (2023: 2.68%,
and 2.70% with $480m, as printed). Schwab's 2.77% stays 0.03
above its printed 2.74%: its rates are not the printed interest divided by
the printed balance (14,843 / 424,233 = 3.50% against 3.47% printed for the
asset yield too), so the difference is in how Schwab averages, not in the
reading.

Goldman Sachs's row reads "Interest-earning assets | 1,662,383 | 1,572,252 |
1,436,463" (the six asset rows above it add up to 1,662,383), so its 2025
margin is 13,559 / 1,662,383 = **0.82%**, exactly the "Net yield on
interest-earning assets" it prints (0.51% and 0.44% for 2024 and 2023 too).
Morgan Stanley's reads "Total | $997,371 | $59,063 | 5.9% | $904,583 | ...":
10,046 / 997,371 = **1.01%** for 2025, 0.95% for 2024 and, from its 2023
table, 8,230 / 883,888 = 0.93% for 2023. Morgan Stanley
prints no margin, only a "net interest rate spread" of 0.9% (the 5.9% asset
yield minus the 5.0% paid on its liabilities), so its figure is checked by
hand against the table's own interest lines rather than a printed margin. A
broker's margin is far below a lender's (Capital One 7.84%) because most of
its interest-earning assets are low-spread resale agreements and securities
borrowed. Where no row passes, the margin is "not available": Interactive
Brokers prints its interest-earning balances with no total row, and a total
under any label not listed above is not read either. Each ratio has a
dbt rule that fails the build outside a wide range (-5% to 25% for the
provision ratio, -5% to 15% for net interest income to assets, 0% to 10% for
net interest margin), and each average balance figure must be for a year its
10-K prints (its own or one of the two before), from 2019 on.

**Wells Fargo's loans.** Provision to average loans needs the loans total at
two year ends. Since 2022 Wells Fargo tags its loans in XBRL only by
portfolio (commercial, consumer and so on), never the total, so the ratio was
"not available". Its balance sheet in Exhibit 13 prints the total on one
line, "Loans (includes assets pledged as collateral of $1,161 and $461) |
986,167 | 912,745", and the app reads that line by a second stated rule: the
"Consolidated Balance Sheet" heading followed by an "Assets" line (so the
contents page, which also names the statement, is skipped), the years and
"in millions" between them, and the first line labelled "Loans" before
"Total assets". The printed figure is used only where no tagged figure
exists, and the statement shows it as "printed in the EX-13 balance sheet".
So for 2025:

- Provision to average loans = 3,658 / ((986,167 + 912,745) / 2) =
  3,658 / 949,456 = **0.39%**. 2024 stays "not available": this 10-K prints
  no 2023 balance sheet.

BNY prints its balance sheet in its exhibit too, and its printed loans
(80,615 and 71,570) equal the ones it tags, which checks the rule.

**When a line is not tagged.** Walmart does not tag "gross profit". Gross margin
is then computed as (revenue - cost of sales) / revenue, and the formula shown in
the app says "gross profit not tagged" so the reader knows.

### Trailing twelve months (TTM)

A fiscal year can be old news. Coca-Cola's latest 10-K covers the year to
31 December 2025, Apple's the year to 26 September 2026 and Walmart's the
year to 31 January 2026, so comparing their latest fiscal years compares
periods that end up to ten months apart. Analysts fix this with the
**trailing twelve months**: the latest four quarters added up, whatever the
fiscal calendar. For Coca-Cola that is the twelve months to 2 October 2026,
for Apple to 26 September 2026, so both describe almost the same recent year.

**Where the quarters come from.** Each quarter a company files a 10-Q with
the quarter's own three months and, for most lines, the year to date. There is
no 10-Q for the fourth quarter: the 10-K reports the whole year instead. So:

1. A quarter's figure is the 10-Q's three-month figure. Where the 10-Q gives
   only the year to date (the cash flow statement usually does), the quarter
   is the year to date at its end minus the year to date at the end of the
   previous quarter. It is marked as derived.
2. The **fourth quarter is the fiscal year minus the first three quarters**,
   also marked as derived, citing the 10-K and the three 10-Qs.
3. The same rules as for years apply: the first tag in the dictionary's order
   that gives a value wins, and when a later 10-Q repeats a quarter (as last
   year's comparative column), the later filing wins.
4. A TTM figure is the sum of four quarters **only if all four are there and
   follow each other with no gap**: each quarter must start the day after the
   previous one ends. If a quarter is missing, the TTM figure reads "not
   available"; it is never three quarters, and never the fiscal year instead.
5. Balance sheet lines (equity, debt, cash) are not added up: a TTM ratio uses
   their value at the latest quarter end. So TTM return on equity is TTM net
   income / equity at the latest quarter end, where the yearly ROE divides by
   the average of two year ends.

**Worked example, Apple, twelve months to 27 June 2026** (revenue, $m):

| Quarter | How | Filing | Revenue |
|---|---|---|---|
| Q4 FY2025 (to 27 Sep 2025) | FY2025 416,161 - Q1 124,300 - Q2 95,359 - Q3 94,036 | 10-K 0000320193-26-000026 and the three 10-Qs below | 102,466 |
| Q1 FY2026 (to 27 Dec 2025) | three-month figure | 10-Q 0000320193-26-000006 | 143,756 |
| Q2 FY2026 (to 28 Mar 2026) | three-month figure | 10-Q 0000320193-26-000013 | 111,184 |
| Q3 FY2026 (to 27 Jun 2026) | three-month figure | 10-Q 0000320193-26-000020 | 109,417 |
| **TTM** | sum of the four | | **466,823** |

A quicker way to check it: last fiscal year plus this year to date minus last
year to date, 416,161 + 364,357 - 313,695 = 466,823. The same window gives
free cash flow of 146,724 - 10,041 = $136,683m and, on equity of $107,520m
at 27 June 2026, a TTM ROE of 128,930 / 107,520 = 119.9%. The test
`tests/test_ttm.py` redoes these sums from the SEC file and compares them
with the app. When Apple's latest quarter is its fiscal year end (26
September 2026), the TTM is exactly fiscal 2026: $478,834m.

The TTM figures are SQL (the dbt models `fundamentals_quarterly`, `ttm` and
`ratios_ttm`): window functions add each line over the quarter and the three
before it, count how many of the four report it, and check that the four
follow each other. The Company view shows a TTM column next to the fiscal
years (on the balance sheet, the value at the latest quarter end); hover a
figure to see its four quarters and their accession numbers.

**How far back.** Quarters are kept from those ending in 2021. The first
fourth quarter that can be worked out is therefore fiscal 2021's, so TTM
figures start in late 2021 and TTM growth (below) in late 2022: three years
of growth history. A company whose fiscal year starts in the autumn, such as
Apple, had its first quarter of fiscal 2021 end in 2020, so its history
starts a year later.

**When the SEC's summary file stops early.** The quarters come from the
SEC's "company facts" file, one summary per company of every number its
filings tagged. For seven companies (Citigroup, Duke Energy, NextEra,
Prologis, Southern, Constellation and Williams) that summary stopped at an
earlier 10-Q although EDGAR held their later ones; Duke's ended with March
2026, so its TTM was six months behind everyone else's. For those filings
the app reads the 10-Q's own XBRL file (the machine-readable copy of the
report that EDGAR publishes next to it) instead:

1. It lists the company's 10-Qs filed after the newest filing in the summary.
2. In each filing's EDGAR folder it opens the XBRL file and keeps only
   figures about the company as a whole. A utility holding company such as
   Duke reports its subsidiaries in the same file, marked as such; those
   are left out, as are business-segment figures.
3. Each figure keeps the 10-Q's accession number and the address of the file
   it came from, and from there the rules above apply unchanged.

Thirteen 10-Qs were read this way. Duke's revenue for the quarter to
30 September 2026, $9,101m, comes from 10-Q 0001326160-26-000051, and its
TTM revenue to that date is 7,773 + 8,995 + 7,428 + 9,101 = $33,297m
(`tests/test_xbrl_instance.py` works it from the files). Every company's
latest TTM now ends within 92 days of the latest one.

### TTM growth and the margin history

Growth on the TTM compares the twelve months to a quarter end with the twelve
months to the same point a year earlier: **TTM revenue / TTM revenue a year
earlier - 1**, and the same for operating income and net income. That needs
eight quarters, and all eight must be there and follow each other: the
current window, the window a year earlier, and no gap where they meet. If any
quarter is missing, growth reads "not available". Growth from a loss (or from
zero) to a profit is not a meaningful percentage, so it reads "not available"
too.

**Worked example, Coca-Cola, twelve months to 2 October 2026** ($m):

| | Revenue | Operating income | Net income |
|---|---|---|---|
| Q4 2024 = FY2024 - Q1 to Q3 2024 | 47,061 - 35,517 = 11,544 | 9,992 - 7,283 = 2,709 | 10,631 - 8,436 = 2,195 |
| Q1 2025 | 11,129 | 3,659 | 3,330 |
| Q2 2025 | 12,535 | 4,280 | 3,810 |
| Q3 2025 | 12,455 | 3,982 | 3,696 |
| **TTM to 26 Sep 2025** | **47,663** | **14,630** | **13,031** |
| Q4 2025 = FY2025 - Q1 to Q3 2025 | 47,941 - 36,119 = 11,822 | 13,762 - 11,921 = 1,841 | 13,107 - 10,836 = 2,271 |
| Q1 2026 | 12,472 | 4,359 | 3,924 |
| Q2 2026 | 13,380 | 4,672 | 4,425 |
| Q3 2026 | 13,380 | 4,465 | 4,009 |
| **TTM to 2 Oct 2026** | **51,054** | **15,337** | **14,629** |
| **Growth** | 51,054 / 47,663 - 1 = **7.1%** | 15,337 / 14,630 - 1 = **4.8%** | 14,629 / 13,031 - 1 = **12.3%** |

The fiscal-year figures come from the FY2025 10-K (0001628280-26-010047), the
quarters from the 10-Qs 0001628280-26-028802, -050503 and -067844 (which also
repeat the 2025 quarters) and, for 2024, 0000021344-25-000029, -000061 and
0001628280-25-046054; `tests/test_ttm_growth.py` redoes every line. The
operating margin was 15,337 / 51,054 = 30.0% against 14,630 / 47,663 = 30.7%
a year earlier: sales grew faster than operating profit.

The dbt model `ttm_growth` does this with a window function that looks four
quarters back from each quarter end and checks that the eight quarters join
up; it also keeps the TTM operating and net margin at every quarter end, so a
company's rows read as its margin history. Fourteen schema tests check that
the year-earlier window is exactly four quarters back, that the eight
quarters span about two years (700 to 760 days), that nothing is filled in
when they do not join, and that each growth equals the formula above. The
screener's TTM period shows revenue, operating income and net income growth.

### Calendar years: the same twelve months for every company

The TTM puts every company on its latest four quarters, but those still end
on different dates (2 October 2026 for Coca-Cola, 31 October for Walmart,
3 December for the latest). When analysts compare peers they usually
**calendarise**: they restate each company onto the calendar year, so that
"2025" means the same twelve months for all of them. The screener and the
Compare tab offer this as the period **Calendar 2025**.

**The rule.** A company's calendar year 2025 is its **four fiscal quarters in
a row whose last one ends within 46 days of 31 December 2025**. Forty-six
days is half a quarter: for a company whose quarters end every three months,
exactly one quarter end falls that close to 31 December, so the rule picks one
quarter without anyone choosing it by hand. How it plays out:

| Company | Fiscal year ends | Quarter end nearest 31 Dec 2025 | Calendar 2025 = |
|---|---|---|---|
| Coca-Cola | 31 December | 31 Dec 2025 (0 days) | its fiscal 2025, Q1 to Q4 |
| Apple | last Saturday of September | 27 Dec 2025 (4 days before) | Q2, Q3, Q4 of fiscal 2025 and Q1 of fiscal 2026 |
| Walmart | 31 January | 31 Jan 2026 (31 days after) | its fiscal 2026, Q1 to Q4 |
| Oracle | 31 May | 30 Nov 2025 (31 days before) | Q3, Q4 of fiscal 2025 and Q1, Q2 of fiscal 2026 |
| Costco | Sunday nearest 31 August | 23 Nov 2025 (38 days before) | Q2, Q3, Q4 of fiscal 2025 and Q1 of fiscal 2026 |

Costco is the one case where two quarter ends are within 46 days: its first
quarter is 12 weeks to late November and its second 12 weeks to mid-February
(15 February 2026, 46 days after). The rule then takes the **nearer** one
(the earlier one if both were equally near). Walmart's "calendar 2025" runs
a month into 2026; that is as close as its filings allow, since Walmart
reports no quarter ending in December. On calendar 2025, 79 of the 100
companies close on 31 December itself, 6 within a week of it and 15 further
away.

**Refusing a year.** The four quarters must be all there and must join: each
quarter numbered one after the previous (fiscal year x 4 + quarter) and
starting the day after the previous one ends. If a quarter is missing, or the
first quarter's start date is not stored, the year reads "not available" with
the reason; it is never three quarters, and never the fiscal year instead.
Each figure (revenue, operating income, net income, free cash flow) also needs
all four quarters to report it. On the committed data all 100 companies have
a calendar 2025, 99 with revenue (BNY's 10-Qs tag no revenue line); 17
company-years from 2020 to 2023 are refused, all but one (BlackRock 2023)
in the first year of stored 10-Qs.

**Worked example, Apple, calendar 2025** (revenue, $m):

| Quarter | Filing | Revenue |
|---|---|---|
| Q2 FY2025, to 29 Mar 2025 | 10-Q | 95,359 |
| Q3 FY2025, to 28 Jun 2025 | 10-Q | 94,036 |
| Q4 FY2025, to 27 Sep 2025 = FY2025 - Q1 to Q3 | 10-K | 416,161 - 124,300 - 95,359 - 94,036 = 102,466 |
| Q1 FY2026, to 27 Dec 2025 | 10-Q | 143,756 |
| **Calendar 2025** | | **435,617** |

A shortcut checks it: the fiscal year 2025 minus its first quarter plus the
first quarter of fiscal 2026, 416,161 - 124,300 + 143,756 = 435,617. Apple's
fiscal 2025 (416,161) covers October 2024 to September 2025; the calendar
year moves the window forward by one quarter, which here contains the
holiday quarter, Apple's largest.

**Walmart, calendar 2025** is its fiscal 2026: 165,609 + 177,402 + 179,496
+ 190,656 = 713,163, the total revenues printed in its fiscal 2026 10-K (the
fourth quarter is the year minus the three 10-Qs, so the four always add back
to the year). Against calendar 2024 (fiscal 2025, 680,985) that is growth of
713,163 / 680,985 - 1 = 4.7%. `tests/test_calendar.py` redoes both with each
filing's accession number.

**Ratios and growth.** `ratios_calendar` computes the same ratios as the TTM
from the calendar-year sums: gross, operating, net and free cash flow margin,
ROE and ROIC (on the balance sheet at the last quarter end), debt to equity
and the current ratio. Growth compares calendar 2025 with calendar 2024 of
the same company, only when the two years are eight quarters in a row
(calendar 2024 closes exactly four quarters before and ends the day before
calendar 2025 starts) and calendar 2024's figure is positive. The market
multiples have no calendar version (they price the latest close against the
latest 10-K or TTM), and neither does the percentile filter, so those read
"not available" on this period.

**How it is checked.** Twenty-eight dbt schema tests cover the key (one row
per company and calendar year), the 46-day rule both ways (every calendar
year closes within 46 days of its 31 December, and every quarter within 46
days of a 31 December closes a calendar year or a nearer quarter does),
contiguity, the window's length (350 to 380 days), the growth formula, and
that every calendar year equals the TTM at its closing quarter. The benchmark
recomputes every calendar column and ratio in separate Python written from
the rule above (0 mismatches in 18,252 values), and the evaluation suite does
the same from the quarterly figures it rebuilt from the raw 10-Q and 10-K rows.

### Where the return on equity comes from: the DuPont parts

Return on equity (ROE) is net income divided by average shareholders'
equity: how much profit the owners' money earned in a year. One number
cannot say why it is high or low. Two companies can both earn 20% on equity,
one by keeping a large share of each sale as profit, the other by borrowing
heavily so that a thin profit is spread over very little equity. The
**DuPont split** (named after the chemical company whose finance staff
devised it about a century ago) writes ROE as a product of parts, each of
which answers one question:

    ROE = net margin       x  asset turnover      x  equity multiplier
        = NI / revenue     x  revenue / assets    x  assets / equity
          profit per $1       sales per $1 of        assets per $1 of
          of sales            assets                 equity (leverage)

Revenue and assets cancel, so the product is exactly NI / equity. Every asset
is financed by equity or by liabilities, so an equity multiplier of 3.6
means $1 of equity carries $3.60 of assets, $2.60 of them paid for by
debt and other liabilities.

The **five-step** form opens up the net margin into three more parts:

    net margin = NI / pre-tax income  x  pre-tax income / operating income  x  operating income / revenue
               = tax burden           x  interest burden                    x  operating margin

The tax burden is the share of pre-tax profit left after tax (0.82 means 18%
went in tax). The interest burden is the share of operating profit left after
everything between operating income and pre-tax income: mostly interest, but
also interest income, gains and equity-method income from companies the
business part-owns. It can be above 1 when those add more than interest
takes away, as for Coca-Cola, which earns a share of its bottlers' profits.

**Averages.** Assets and equity are balance sheet figures (one date), while
net income and revenue are earned over a year. So both are averaged over the
balance at the start and at the end of the year, exactly as the ROE in the
ratio table: for a fiscal year, this 10-K's year end and the previous one;
for the TTM and the calendar year, the latest quarter end and the quarter end
four quarters before. The first stored year has no opening balance, so its
turnover, multiplier and ROE read "not available (no FY2015 balance sheet
stored for the opening balance)", never a figure on the closing balance
alone.

**Worked example, Coca-Cola FY2025** ($m, 10-K 0001628280-26-010047):

    average assets = (104,816 + 100,549) / 2 = 102,682.5
    average equity = (32,169 + 24,856) / 2   =  28,512.5

| Part | Arithmetic | Result |
|---|---|---|
| Net margin | 13,107 / 47,941 | 27.3% |
| Asset turnover | 47,941 / 102,682.5 | 0.47x |
| Equity multiplier | 102,682.5 / 28,512.5 | 3.60x |
| **ROE (three steps)** | 27.3% x 0.47 x 3.60 | **46.0%** |
| Tax burden | 13,107 / 15,998 | 0.819 |
| Interest burden | 15,998 / 13,762 | 1.162 |
| Operating margin | 13,762 / 47,941 | 28.7% |
| **ROE (five steps)** | 0.819 x 1.162 x 28.7% x 0.47 x 3.60 | **46.0%** |

So Coca-Cola's 46% ROE is a high margin (27 cents of profit per dollar of
sales) on a slow asset base (47 cents of sales per dollar of assets, much of
it brand value and investments in bottlers), multiplied 3.6 times by
leverage. Without the leverage the same business would earn
27.3% x 0.47 = 12.8% on its assets.

**Which part moved ROE.** Because ROE is a product, its logarithm is a sum:
ln ROE = ln(tax burden) + ln(interest burden) + ln(operating margin) +
ln(asset turnover) + ln(equity multiplier). The change in ln ROE between two
years is therefore exactly the sum of the changes in the log of each part,
and each part's log change is its share of the move, whatever order the
parts are taken in (unlike the "change one at a time" method, whose answer
depends on the order). A log change of +0.10 is roughly a 10% rise.
The card takes the earliest and the latest fiscal year that have all three
parts, splits by the five parts when both years have them (else by three),
and names the largest. For Coca-Cola, from FY2017 to FY2025:

| Part | FY2017 | FY2025 | ln(FY2025 / FY2017) |
|---|---|---|---|
| Tax burden | 1,248 / 6,890 = 0.181 | 0.819 | +1.509 |
| Operating margin | 21.4% | 28.7% | +0.293 |
| Interest burden | 0.888 | 1.162 | +0.269 |
| Equity multiplier | 4.36x | 3.60x | -0.192 |
| Asset turnover | 0.41x | 0.47x | +0.122 |
| **ROE** | **6.2%** | **46.0%** | **+2.000** (the sum) |

The tax burden moved ROE most: in 2017 Coca-Cola booked the one-off charge
of the US tax reform, so only 18 cents of each pre-tax dollar reached net
income. Leverage went the other way: the multiplier fell from 4.36 to 3.60
as equity grew faster than assets. Across the 100 companies 82 can be split
this way; the largest mover is the equity multiplier for 21, operating
margin for 18, tax burden for 16, net margin for 14 (three-step only), asset
turnover for 9 and interest burden for 4. For 17 a part changed sign between
the two years (a loss year, or equity that turned negative), and the log of
a negative ratio does not exist, so the card names the part and does not
split; one company has fewer than two years with all three parts.

**Negative equity.** A company that has bought back more shares than its
accumulated profits (McDonald's, Starbucks, Home Depot in some years) can
have negative shareholders' equity. Its ROE is then negative even though it
is profitable, which reads as a loss but is not. The mart keeps these years
and flags them (`negative_average_equity`); on the card the ROE and
multiplier points are crosses in the negative colour and a sentence names
the periods. McDonald's FY2025: average equity -2,794, net income 8,563, so
an equity multiplier of -20.53 and ROE of -306.5%. The useful parts there
are the margin and turnover; the leverage part has no meaning. Of 999 stored
fiscal years 66 (18 companies) are on negative average equity, and 9 of the
100 companies end their latest fiscal year with negative equity: AbbVie,
Booking, HCA, Lowe's, Marriott, McDonald's, McKesson, Philip Morris and
Starbucks.

**AbbVie's 15,367%.** AbbVie's equity went from +3,325 at the end of 2024 to
-3,270 at the end of 2025, so average equity is (3,325 - 3,270) / 2 = 27.5
($27.5 million on assets of about $134 billion) and ROE is 4,226 / 27.5 =
153.67, or 15,367%. The parts show it at once: net margin 6.9%, asset
turnover 0.45x, both ordinary; the equity multiplier is 4,893x. The card
flags such a year too ("equity is negative at one of the two dates"); 12
fiscal years are in this position.

**Missing parts.** A part needs every input and a non-zero denominator,
otherwise it is "not available" with the reason, never zero. Banks and
insurers tag no operating income (25 companies in most years), so their
interest burden, operating margin and five-step ROE are missing while the
three-step parts are there. Of 999 fiscal years 872 have the three-step
split and 624 the five-step; of the 100 TTM and calendar 2025 rows, 98 have
the three steps and 68 the five.

**Two cautions on the burdens.** The tax burden divides net income
attributable to the company's shareholders by pre-tax income of the whole
group, so the minority owners' share of subsidiaries also counts as "tax",
and a tax refund or a gain in discontinued operations can push it above 1
(158 of 956 fiscal years, 55 of them with a negative tax charge). Four
companies (BNY, McDonald's, Oracle and Procter & Gamble in some years) are
stored with pre-tax income tagged only as the US part
(`IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic`, the last tag
in the dictionary), so their tax burden is above 1 in 31 of those 32 years
(McDonald's 2.60 in FY2025) and their interest burden too low; the product
is still their ROE, but the split between the two burdens is not.

**How it is checked.** Eighteen dbt schema tests on `ratios_dupont`: one row
per company and period, one TTM and one calendar year per company, a row for
every stored fiscal year, the three parts multiplying to mart.ratios' ROE
within 1e-9 wherever all three exist (and to net income over average
equity), the five parts to the three-part product and the three burdens to
the net margin, a part NULL exactly when it has a reason, and the
negative-equity flag. The evaluation suite recomputes every part of every
row from the raw 10-K and 10-Q figures in separate Python (`dupont` family,
10,791 values). `tests/test_dupont.py` repeats the Coca-Cola arithmetic
above with each input checked against the SEC file, removes Coca-Cola's
pre-tax income tags and checks that both burdens read "not available"
while the three steps stay, and tampers with the mart to see each schema
test fail.

### Trends and the bridge: how to read them

The tables give one number per cell. The Trends card in the Company view
draws the same stored numbers so a trend or a leak shows at a glance.

**The small multiples.** Three bar charts, side by side on a wide screen and
one above the other on a phone: revenue, operating income and free cash flow
(operating cash flow minus capital expenditure) for every fiscal year stored.
Each chart has its own scale, because operating income is a fraction of
revenue and would be a flat line on revenue's scale; compare the shapes, not
the bar heights across charts. When the trailing twelve months end after the
latest fiscal year, they are a last, hatched bar after a dotted rule: it is a
different kind of period (four quarters added up), not another fiscal year.
For Apple the latest quarter ends on the last day of fiscal 2026, so the TTM
equals that year and is not drawn twice.

**The margins.** Gross, operating and net margin as three lines on one
percent axis: the gap between the gross and the operating line is what
running the business costs per dollar of sales; the gap between operating
and net is interest, other items and tax. Coca-Cola's net margin drops to
3.4% in 2017 while the operating line hardly moves, so the dip came from
below operating income; the 2017 bridge shows where: income tax of $5,607m
on pretax income of $6,890m.

**The bridge (waterfall).** One year at a time, read top to bottom. A blue bar
from zero is a figure as stored: revenue, gross profit, operating income,
pretax income, net income, operating cash flow and free cash flow. Between
two blue bars, floating bars show what moves you from one to the next: red
takes money away, green adds it, and each starts where the previous one
ended. The steps are the lines the company tags (cost of revenue, R&D, SG&A,
income tax, capital expenditure), plus one hatched step for whatever those
lines do not explain, worked out as the difference so the bars always land
exactly on the next stored figure. Its hover gives the subtraction.

**Worked example, Coca-Cola FY2025** ($m, 10-K 0001628280-26-010047):

| Bar | Figure | Where it comes from |
|---|---|---|
| Revenue | 47,941 | `Revenues`, as filed |
| Cost of revenue | -18,397 | `CostOfGoodsAndServicesSold` |
| Gross profit | 29,544 | `GrossProfit` |
| R&D | not available | Coca-Cola has no R&D line: a gap, not a zero |
| SG&A | -14,521 | `SellingGeneralAndAdministrativeExpense` |
| Other items to operating income (hatched) | -1,261 | 13,762 - 29,544 + 14,521; the 10-K prints "other operating charges" of 1,261 |
| Operating income | 13,762 | `OperatingIncomeLoss` |
| Non-operating items (hatched) | +2,236 | 15,998 - 13,762: interest income, equity income and other income less interest expense |
| Pretax income | 15,998 | as filed |
| Income tax | -2,861 | `IncomeTaxExpenseBenefit` |
| Noncontrolling interests and other (hatched) | -30 | 13,107 - 15,998 + 2,861; the 10-K prints 30 for noncontrolling interests |
| Net income | 13,107 | `NetIncomeLoss` (attributable to shareowners) |
| Non-cash items and working capital (hatched) | -5,699 | 7,408 - 13,107 |
| Operating cash flow | 7,408 | as filed |
| Capital expenditure | -2,112 | `PaymentsToAcquirePropertyPlantAndEquipment` |
| Free cash flow | 5,296 | 7,408 - 2,112, derived |

Revenue 47,941 plus all the steps (-42,645) is 5,296, the free cash flow,
and the line under the chart says so. Two things stand out that the table of
figures hides: of every dollar of sales 11 cents reach free cash flow, and
operating cash flow (7,408) is well below net income (13,107), as in 2024,
while in every stored year from 2016 to 2023 it was above.

If a total is missing (J&J tags no operating income), its row says "not
available" and the hatched step runs from the last figure that exists to the
next one, named "Other items, gross profit to pretax income" so it is clear
what it spans. Hover any bar or point for its XBRL tag, the accession number
of the filing and whether it is derived; a TTM figure lists its four
quarters. `tests/test_trends.py` checks every bar and point against the marts
for Apple and Coca-Cola, finds each hand-typed figure in the filing text, and
checks for every company and year that the steps add up to the last bar
within $1.

### The income flow: where each revenue dollar went

The waterfall answers "how do we get from revenue to free cash flow?" one
step at a time. An earnings release usually answers a simpler question with
a different picture: of the money that came in, where did it go? Under the
waterfall, for the year its control picks (or the TTM), the Trends card draws
the income statement as a flow (a Sankey diagram): each box is a figure, and
the width of each band between two boxes is the money that moves from one to
the other.

**How it is read.** Left to right. Revenue splits into cost of revenue and
gross profit; gross profit into R&D, SG&A, other operating costs and
operating income; operating income into interest expense, income tax, other
expense and net income. Blue boxes are totals as stored, red boxes are what
a total paid for, green boxes flow in. The two ends are the stored figures:
everything that leaves revenue arrives somewhere, and everything that
arrives in net income came from somewhere.

**Stored figures, and one derived box per step.** Every box is the figure
the 10-K tags, with its XBRL tag and accession in the hover, except one box
per step called "other", which is worked out as the difference so the bands
add up: gross profit minus R&D minus SG&A minus operating income is the
other operating costs. Its label says "derived" and its hover gives the
subtraction with each figure. A line the company does not tag is never drawn
as zero: it is folded into that step's "other" box, and the box's formula and
the sentence under the chart name it ("R&D is not tagged ..., so it is folded
into the 'other' node between gross profit and operating income"). A total
that is not tagged (gross profit at Amazon, operating income at J&J) is
skipped: the lines on both sides of it then flow straight from the total
before to the total after.

**A step that adds money.** Most steps take money away. When one adds it,
an other-income gain, a tax benefit, a bank releasing credit loss reserves,
that figure is negative on the statement and has nowhere to "go"; it is
drawn as an inflow instead, a green box of its own that flows into the step.
Inside a step the money is matched in order (the north-west corner rule):
the total coming in pays the first cost, then the next, and what is left
goes on to the next total; an inflow covers what remains. Carvana's fiscal
2025 shows why the order matters: operating income of $1,881m pays the
$505m of interest and $1,376m of the other expense, and its $2,785m income
tax benefit pays the other $1,378m of it and the $1,407m of net income.

**Banks.** A bank has no cost of goods. Its revenue is drawn as net interest
income (the stored figure) plus noninterest income (revenue minus net
interest income, derived), and revenue splits into the provision for credit
losses, noninterest expense and the rest (derived) and income before tax,
which splits into income tax and net income. JPMorgan 2025 in $m: 95,443 +
87,004 = 182,447 of revenue; 14,212 of provision; 95,640 of expense and
other; 72,595 before tax; 15,547 of tax; 57,048 of net income.

**Worked example, Coca-Cola FY2025** ($m, 10-K 0001628280-26-010047):

| Box | Figure | Where it comes from |
|---|---|---|
| Revenue | 47,941 | `Revenues` |
| Cost of revenue | 18,397 | `CostOfGoodsAndServicesSold` |
| Gross profit | 29,544 | `GrossProfit`; 18,397 + 29,544 = 47,941 |
| SG&A | 14,521 | `SellingGeneralAndAdministrativeExpense` |
| Other operating costs (derived) | 1,261 | 29,544 - 14,521 - 13,762; R&D is not tagged and is named as folded in here |
| Operating income | 13,762 | `OperatingIncomeLoss` |
| Interest expense | 1,654 | `InterestExpense` |
| Income tax | 2,861 | `IncomeTaxExpenseBenefit` |
| Other income, net (derived, an inflow) | 3,860 | 13,762 - 1,654 - 2,861 - 13,107 = -3,860: interest income, equity income and other income, less noncontrolling interests |
| Net income | 13,107 | `NetIncomeLoss`; 13,762 - 1,654 - 2,861 = 9,247 from operating income, plus 3,860 |

The sentence under the chart reads: revenue $47,941m less costs $38,694m plus
inflows $3,860m leaves net income $13,107m (27.3% of revenue). What the table
of figures hides and the picture shows: more than a quarter of Coca-Cola's
net income in 2025 did not come through operating income at all.

**When there is no chart.** Two cases give the reason instead. If cost of
revenue and gross profit are both tagged but do not add up to revenue within
$1m, there is no honest "other" to put between them, and the sentence gives
the three figures. And a flow cannot split a loss: when gross profit,
operating income, income before tax or net income is zero or below, there is
nothing to divide. On the latest fiscal year 95 of the 100 companies are
drawn; CrowdStrike, Intel, Cloudflare and Snowflake have an operating loss,
and Booking tags no net income for fiscal 2025. For the TTM, R&D, SG&A,
interest, net interest income and the provision are not read from the 10-Qs,
so they are folded into "other" and named.

**On a phone.** The diagram keeps a width of 720 px so its labels stay whole;
on a narrower screen its box scrolls sideways (it takes keyboard focus, so the
arrow keys scroll it too) and nothing else on the page is wider than the
screen. "Show data" under it lists every band (from, to, amount) and every box
(amount, as filed or derived, and its tag and accession or formula).

**Motion.** The box fades in with the design system's duration and easing,
switched off under the browser's reduced-motion setting, and the figure's own
layout transition follows the same tokens. One motion is not under them:
when the year changes, plotly.js moves a Sankey's bands to their new places
over a fixed 500 ms of its own, which no setting reaches.

`tests/test_income_flow.py` works Apple's and Coca-Cola's fiscal 2025 flows
by hand, checks on every company's latest year that every box's inflows equal
its outflows within $1m and that every "other" box is its formula worked
again from the stored lines, removes Apple's R&D tag and finds it folded into
"other" with the note, and checks the reasons, a bank, the inflows and the
TTM. The view trace (section 14) reads every box, band, label and hover back
against the raw 10-K values.

### Quarters: the derived fourth quarter and year-on-year growth

A fiscal year hides its seasons. Walmart and Costco take more of their sales
around the holidays, chip makers ship in cycles, and a yearly bar averages
all of that away. The **Fiscal year / Quarter** switch at the top of the
Trends card redraws it for every fiscal quarter from fiscal 2021: revenue,
operating income and free cash flow as bars, the three margins per quarter,
and a heat strip of revenue growth. The choice is kept in the address
(`/?ticker=WMT&trends=q`), so a quarter view can be bookmarked or sent.

**Where a quarter's figures come from.** A company files a 10-Q after each
of its first three quarters, and these give three-month figures. The cash flow
statement in a 10-Q is often year to date only (six months, nine months), so
the second quarter's cash flow is the six months minus the first three months,
and so on. No 10-Q is filed for the fourth quarter: the 10-K reports the whole
year instead. The fourth quarter is therefore worked out:

    fourth quarter = fiscal year (10-K) - first quarter - second quarter - third quarter

Walmart, fiscal 2026 (February 2025 to January 2026), $m:

| | Revenue |
|---|---|
| Fiscal year, 10-K 0000104169-26-000055 | 713,163 |
| Nine months to 31 October 2025, 10-Q 0000104169-26-000174 | 522,507 |
| Fourth quarter, November to January | 713,163 - 522,507 = 190,656 |

The chart draws a fourth-quarter bar hatched, and its hover gives the
subtraction with the accession of the 10-K and of each 10-Q. Because it is a
difference, a fourth quarter can only be as good as the three 10-Qs: if one
of them is missing, the fourth quarter is "not available" too, never a guess.

**Growth: against the same quarter a year earlier.** Walmart's fourth quarter
is its largest every year. Compared with the quarter before it (179,496), it
would show 6.2% "growth" that is really just the holidays. The card compares
each quarter with the same quarter one year earlier instead. Walmart's fourth
quarter of fiscal 2025 was 680,985 - 500,431 = 180,554, so:

    growth = 190,656 / 180,554 - 1 = 5.6%

The heat strip puts these figures in a grid: fiscal years across, Q1 to Q4
down. Blue is growth, red a decline and grey about zero; the darker the
colour, the bigger the change. Read a row across to see one season over the
years, and a column down to see one year's seasons. A cell marked n/a is a
quarter whose growth cannot be worked out: the quarter itself or the one a
year earlier is missing, or the earlier figure is zero or negative (growth
from a loss means nothing). The hover says which. Two other cases are
flagged in the hover rather than hidden. Some retailers use 52-week years
with a 53rd week every five or six years. Costco's fourth quarter is 16
weeks, but it was 17 weeks in fiscal 2023, so its fiscal 2024 fourth quarter
(112 days) is compared with one of 119 days, and part of the change is the
missing week. And Apple's fourth quarter of fiscal 2021 is a gap, because its
first quarter of that year is not stored and the subtraction cannot be done.

**The margins by quarter** are each quarter's own figures over its own
revenue. A fourth quarter's point is an open circle, since it comes from the
subtraction. `tests/test_trends_quarterly.py` works Apple's and Walmart's
fiscal 2026 by hand from the 10-Qs and the 10-K, including the derived fourth
quarter. It removes one 10-Q's revenue (Apple's second quarter of fiscal 2025)
and checks that the quarter, the two growth cells that need it and the fourth
quarter worked from it all read "not available". The view trace (section 14)
recomputes every bar, point and heat cell of all 100 companies from
mart.fundamentals_quarterly.

### Percentile within the industry: is 18% high?

A margin of 18% means little on its own. For a software company it is low,
for a supermarket it would be remarkable. So next to each ratio the Company
view draws a **strip**: one dot for every company in the same SIC division
that reports the ratio, placed from the lowest value on the left to the
highest on the right, a short vertical tick at the division's median, and
the company itself as the larger accent-coloured dot. Under the strip is its
**percentile**, and hovering a dot names that company and its figure. A
switch above the table ranks either the latest fiscal year or the latest
trailing twelve months.

**The division.** The SEC gives every filer a four-digit SIC code; its
first level, the division, groups the codes into broad industries. The 100
companies fall into eight: Manufacturing (25 companies), Finance, insurance
and real estate (24), Services (22), Transportation, communications and
utilities (15), Retail trade (10), Mining (2), Construction (1) and
Wholesale trade (1).

**The percentile.** Line up the companies of the division that have the
ratio from lowest to highest. A company's rank is one plus the number of
companies with a strictly lower value, and its percentile is

    percentile = (rank - 1) / (companies ranked - 1)

so the lowest is 0 and the highest is 100 (the database stores 0 to 1;
this is SQL's PERCENT_RANK). Two companies with the same value share the
lower rank, so neither is put above the other.

Worked example: Coca-Cola's operating margin in FY2025 was 28.7%. Of the 25
manufacturers, 6 have no operating margin (Chevron, GE, IBM, Johnson &
Johnson, Eli Lilly and Merck tag no operating income line), so 19 are
ranked. Eleven of them are below 28.7% (Intel's -4.2% up to Amgen's 24.7%),
so Coca-Cola's rank is 12 and its percentile (12 - 1) / (19 - 1) = 0.611,
shown as the 61st percentile; the division median is 24.6% (AbbVie, the
tenth of 19). Across all 75 companies with an operating margin it is the
45th, (45 - 1) / (75 - 1) = 0.595.

**What is not ranked.** A company without the figure is left out and the
strip says "not available"; it is never ranked as zero. Return on equity and
debt to equity are not ranked when equity at the period end is zero or
negative (9 companies on the fiscal year), and ROIC when invested capital
(equity + debt - cash) is (Booking): a lower debt to equity on negative
equity is not less borrowing, it is the sign of the denominator. This is the
Compare tab's rule. Free cash flow and the TTM revenue and income lines are
dollar amounts, which measure size rather than performance, so they are not
ranked. A company alone in its division with a ratio (Quanta Services in
Construction, McKesson in Wholesale trade) is counted but gets no
percentile: a percentile of one would read as "the lowest".

**What a percentile says.** Only where a figure sits among the companies
that report it, in this universe and this period: Coca-Cola's operating
margin is higher than those of 11 of the 18 other manufacturers that report
one.

**What it does not say.**

- *Good or bad.* A high percentile is a high value. Debt to equity at the
  80th percentile means more borrowing than most, which is not "better".
- *By how much.* The 61st and the 67th percentile can be 28.7% and 33.0%
  or 28.7% and 28.8%; the strip shows the gaps, the percentile does not.
- *Against the whole industry.* The universe is 100 large US filers, not every
  company. Ranked against 19 manufacturers, one company moving changes
  everyone's percentile by about five points.
- *Against like businesses.* A division is broad. Manufacturing puts
  Coca-Cola next to Nvidia and Caterpillar. In Finance only three companies
  have a gross margin (banks report none): UnitedHealth (88.7%), Equinix and
  Welltower, so UnitedHealth is at the 100th percentile of its division only
  because it is compared with two property companies. Read the count under
  each strip: a percentile of 3 companies says little.
- *Against the same year.* Fiscal years end in different months; on the
  latest fiscal year a company whose year ends in January is ranked against
  years that ended up to eleven months earlier. The TTM switch ranks the
  latest four quarters instead (section 3).

**The screener** can filter on the same numbers: choose a ratio under
"Percentile in industry", within the SIC division or across all companies,
and type a range from 0 to 100. A company without a percentile follows the
screener's missing-value rule (section 7): it stays in the list as "not
available" unless the box to drop missing values is ticked.

**How it is checked.** The ranks are a dbt mart, `ratio_percentiles`, with
schema tests that every percentile lies between 0 and 1, equals (rank - 1)
/ (ranked - 1), and that each stored count equals the number of companies
ranked in its group. `tests/test_ratio_percentiles.py` works three
companies' ranks by hand on a five-company fixture with a tie and a missing
value, and the benchmark recomputes every rank, count, percentile and median
in plain Python, by counting the values below each one, from ratios it
recomputes itself from the raw SEC facts (section 13).

### Earnings quality and distress: Piotroski, Altman, Sloan and Beneish

The ratios above say how profitable and how indebted a company is. Four
older, widely used scores ask three other questions: are the reported
profits backed by cash and getting better (Piotroski's F-score, Sloan's
accruals), does the balance sheet look like those of companies that went
bankrupt (Altman's Z-score), and do the statements look like those of
companies that were later caught manipulating their earnings (Beneish's
M-score)? The mart `quality_scores` computes all four for every company and
fiscal year and keeps every input next to the result, so each score can be
traced back to the 10-K lines it came from. The Company view's quality card
lists them for the latest fiscal year, and the screener has a column and a
range filter for the F-score, the Z-score, the cash-flow accrual ratio and
the M-score.

**Piotroski F-score (2000).** Nine yes-or-no tests, each worth 1 point.
Profits and cash flow are divided by total assets at the *start* of the
year (the previous 10-K's balance), as in the paper.

| # | Signal | Scores 1 when |
|---|---|---|
| 1 | Return on assets | net income / opening assets > 0 |
| 2 | Operating cash flow | operating cash flow / opening assets > 0 |
| 3 | Change in ROA | this year's ROA is above last year's |
| 4 | Accruals | operating cash flow is above net income |
| 5 | Change in leverage | long-term debt / average assets fell |
| 6 | Change in liquidity | the current ratio rose |
| 7 | No new shares | the cover-page share count is not above last year's |
| 8 | Change in gross margin | gross margin rose |
| 9 | Change in asset turnover | revenue / opening assets rose |

Rules at the edges, each tested on a made-up company:

- A change of exactly zero is not an improvement and scores 0 (a ROA of
  66 / 1,100 = 6.00% after 60 / 1,000 = 6.00% is 0). So does a profit or a
  cash flow of exactly zero, and an operating cash flow exactly equal to net
  income.
- An unchanged share count is "no new shares" and scores 1. Before the two
  counts are compared, last year's is put on this year's basis by the stock
  splits between them: Netflix's 427,757,100 shares at the end of 2024 are
  4,277,571,000 after its 10-for-1 split of November 2025, more than the
  4,222,162,150 a year later, so it scores 1. Without that step the count
  would look ten times larger and the signal would wrongly be 0. A split is
  only known from the stored price history, so a pair of counts older than
  the first stored close is not compared.
- A signal whose inputs are missing is "not available", with the reason
  ("no FY2022 10-K stored for the beginning assets", "current assets or
  liabilities not tagged in FY2025"). It is never counted as 0.

The score is the number of 1s **out of the signals that could be computed,
and it is always printed with that count**: "6 of 7" is not "6 of 9", and
a company should not lose points for a line its statements do not have.
Banks are the usual case: they print no current assets or gross profit, so
their score is out of 6 or 7. A company's first stored year has no opening
assets and gets no score; its second has no year-before-last and is scored
out of the six signals that need only one earlier year. On the latest fiscal
year 45 of the 100 companies have all nine signals and 55 fewer (34 have 8,
14 have 7, 6 have 6 and 1 has 5); the gross margin signal is the one most
often missing (46 companies), then the current ratio (18) and leverage (14,
where long-term debt is not tagged).

**Altman Z-score (1968) and Z'' (1995).** Altman took manufacturers that had
gone bankrupt and similar ones that had not, and found the weighted sum of
five ratios that best told the two groups apart:

    X1 = working capital / total assets       (current assets - current liabilities)
    X2 = retained earnings / total assets     (profits kept over the company's life)
    X3 = EBIT / total assets                  (operating income)
    X4 = equity / total liabilities
    X5 = revenue / total assets

    Z   = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 1.0 X5     X4 at market value
    Z'' = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4           X4 at book value, no X5

Which one a company gets depends on its SIC code. Manufacturers (SIC 2000 to
3999) get the original Z, whose X4 uses the **market** value of equity. That
value is read point in time: the share count on the cover page of the 10-K
for the year times the closing price on the day the 10-K was filed (the last
close on or before it, at most 5 days earlier), never today's price. Other
non-finance companies get Z'', which Altman built for non-manufacturers: it
drops the revenue term (a retailer turns its assets over far faster than a
steelmaker, whatever its health) and uses book equity. Banks, insurers and
real-estate companies (SIC 6000 to 6799) get no Z-score at all, with that
reason: their balance sheets are loans, deposits and policy reserves, the
model was never fitted on them, and working capital means nothing for a
bank. On the latest fiscal year 25 companies are manufacturers (19 scored),
51 get Z'' (47 scored) and 24 are finance filers with no Z. The 10 without a
score (6 manufacturers such as Johnson & Johnson, Eli Lilly and Merck, and 4
others such as ADP) do not tag operating income (EBIT); it is not rebuilt
from other lines.

The zones are Altman's published cut-offs, and a value on a cut-off is grey:

| Variant | Distress | Grey | Safe |
|---|---|---|---|
| Z | below 1.81 | 1.81 to 2.99 | above 2.99 |
| Z'' | below 1.10 | 1.10 to 2.60 | above 2.60 |

Worked example, Coca-Cola FY2025 (original Z; USD millions from the 10-K,
accession 0001628280-26-010047): X1 = (31,044 - 21,281) / 104,816 = 0.0931;
X2 = 80,382 / 104,816 = 0.7669; X3 = 13,762 / 104,816 = 0.1313; X4 =
4,300,723,069 shares x $79.84 (the close on 20 February 2026, the filing
date) = $343,370m over total liabilities of 70,541 = 4.8677; X5 = 47,941 /
104,816 = 0.4574. Z = 0.1118 + 1.0736 + 0.4333 + 2.9206 + 0.4574 = 5.00,
safe. Most of it is the market's view (the X4 term, 2.92).

Netflix FY2025 (Z'', a service company): X1 = 0.0367, X2 = 0.7605, X3 =
0.2397, X4 = book equity 26,615 / liabilities 28,982 = 0.9184, so Z'' =
0.2406 + 2.4793 + 1.6108 + 0.9643 = 5.29, safe.

On the latest fiscal year 15 manufacturers are safe and 4 grey (AbbVie,
Amgen, Intel and RTX); of the Z'' companies 20 are safe, 14 grey and 13 in
distress.

**What the Z-score cannot say.** It is a screen for balance-sheet stress, fitted on
US manufacturers of the 1940s to 1960s, not a probability of default. Three
cases on the stored data show its limits:

- Utilities and telecoms (Duke, NextEra, Southern, AT&T) fall in Z''
  distress because they run with little working capital and large debts
  against regulated, steady cash flows; the model has no idea of a
  regulated return.
- Companies that have bought back more shares than their accumulated profits
  (Starbucks: retained earnings -30% of assets, negative book equity) score
  as distressed on book values whatever their cash flow.
- A young company with years of losses behind it (Snowflake: retained
  earnings of -104% of assets) is in distress on X2 even with cash in the
  bank. In the other direction, a market value far above liabilities makes
  X4 dominate: NVIDIA's Z of 62.25 says little more than "the market values
  it highly".

**Sloan accruals (1996).** Profit is cash plus accruals: revenue booked but
not yet collected, costs not yet paid. Sloan found that companies whose
profits were mostly accruals tended to report lower profits later. Two
versions, each over average total assets (this year end and last):

    balance sheet: [(change in current assets - change in cash)
                    - (change in current liabilities - change in short-term debt)
                    - depreciation and amortization] / average assets
    cash flow:     (net income - operating cash flow) / average assets

Sloan also takes the change in income taxes payable out of current
liabilities; that line is not in the concept dictionary, so it stays in. The
balance-sheet version needs current assets and liabilities, which banks do
not print, and short-term debt, which companies without any do not tag, so
it exists for 55 of the 100 companies on the latest fiscal year; the
cash-flow version for 99. A positive cash-flow ratio means profit ran ahead
of cash: Coca-Cola's FY2025 is (13,107 - 7,408) / 102,682.5 = 5.55% of
average assets, the second highest of the 100, after a year in which its
operating cash flow fell well below net income (the same fact turns its
Piotroski accrual signal to 0). The cause is in the cash flow statement, not
in the ratio; a high accrual ratio is a question to ask, not a finding.

**Beneish M-score (1999).** Messod Beneish, "The Detection of Earnings
Manipulation", *Financial Analysts Journal* 55(5), 1999, pp. 24-36, took 74
companies the SEC later charged with manipulating their earnings and compared
their statements in the year of the manipulation with those of thousands of
other companies. Eight measures told them apart. Seven are **indices**: this
year's figure over last year's, so 1 means "no change" and the further from
1, the bigger the change. The eighth is a level.

| Index | Formula | What a high value suggests |
|---|---|---|
| DSRI, days sales in receivables | (receivables / revenue) this year / the same last year | sales booked that customers have not paid for |
| GMI, gross margin | gross margin last year / gross margin this year | margins falling: pressure to make up the numbers |
| AQI, asset quality | (1 - (current assets + net PP&E) / total assets) this year / the same last year | more costs parked as long-term "soft" assets |
| SGI, sales growth | revenue this year / revenue last year | fast growth, hard to keep up |
| DEPI, depreciation | depreciation rate last year / this year, rate = depreciation / (depreciation + net PP&E) | assets depreciated more slowly, lifting profit |
| SGAI, SG&A | (SG&A / revenue) this year / the same last year | overheads rising faster than sales |
| TATA, total accruals | (net income - operating cash flow) / total assets | profit not backed by cash |
| LVGI, leverage | ((current liabilities + long-term debt) / total assets) this year / the same last year | more debt, closer to loan covenants |

    M = -4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI
            - 0.172 SGAI + 4.679 TATA - 0.327 LVGI

A score **above -1.78**, the paper's cut-off for this eight-variable model,
is flagged; -1.78 itself is not. Three choices, made here and stated:

- AQI adds net PP&E to current assets, as in the 1999 paper. Short-term
  investments are not added: on a classified balance sheet they are already
  part of current assets, so adding them would count them twice. (Later
  versions add long-term "securities"; there is no such concept here.)
- TATA is the cash-flow form, net income less operating cash flow, rather
  than the paper's balance-sheet changes; net income stands in for income
  from continuing operations.
- Depreciation is the cash flow statement's depreciation and amortization,
  so DEPI includes the amortization of intangibles.

An index is "not available", with the reason, when an input is missing or a
denominator is zero ("receivables not tagged in FY2025", "SG&A is zero in
FY2022 (the denominator)"); the score is then not available either, with
the first missing index's reason, because a score with an index left out
would no longer be Beneish's. Banks, insurers and real-estate companies
(SIC 6000 to 6799) get none: their loans, deposits and interest margins do
not map to receivables, gross margin and PP&E.

Worked example, Coca-Cola FY2025 (USD millions, same 10-K): DSRI = (3,038 /
47,941) / (3,569 / 47,061) = 0.8356; GMI = 61.06% / 61.63% = 0.9909; AQI =
(1 - (31,044 + 9,613) / 104,816) / (1 - (25,997 + 10,303) / 100,549) =
0.9579; SGI = 47,941 / 47,061 = 1.0187; DEPI = (1,075 / 11,378) / (1,050 /
10,663) = 0.9595; SGAI = (14,521 / 47,941) / (14,582 / 47,061) = 0.9775;
TATA = (13,107 - 7,408) / 104,816 = 0.0544; LVGI = ((21,281 + 42,119) /
104,816) / ((25,249 + 42,375) / 100,549) = 0.8994. M = -4.84 + 0.7687 +
0.5232 + 0.3870 + 0.9087 + 0.1103 - 0.1681 + 0.2544 - 0.2941 = **-2.35**,
below the cut-off. The card highlights the two indices furthest from 1, here
DSRI (receivables fell 15% while sales rose 2%) and LVGI (current
liabilities fell), so the reader sees which lines moved the score. TATA is
not ranked with them: its neutral value is 0, not 1.

Netflix FY2025 has no score. Its balance sheet has no receivables line; the
trade receivables sit inside other current assets and are tagged only in a
note, under an element meant for receivables held for sale, which the
receivables concept does not read. So DSRI is not available and the card
says why. The other seven are computed (GMI 0.9499, AQI 1.0052, SGI 1.1585,
DEPI 1.1996, SGAI 0.9697, TATA 0.0150, LVGI 0.9604), and they alone add up
to -3.17 with the constant: DSRI would have to exceed 1.51 for the score to
cross -1.78.

On the latest fiscal year 27 of the 76 non-finance companies have a score
and 3 are flagged: Lowe's (7.25), Micron (0.48) and NVIDIA (-1.15). Gross
margin is the index most often missing (25 companies print no gross profit
or cost of revenue, such as Visa, Duke Energy and NextEra Energy), then depreciation (20,
which tag no depreciation line or no net PP&E) and SG&A (19).

**What the M-score cannot say.** It was fitted on manipulations of 1982 to
1992. In the paper it picked out about half of the manipulators before their
manipulation became public, and any cut-off that catches manipulators also
flags some honest companies; since manipulators are rare, most flags are
false alarms. It reads the direction of a year's changes, not their cause. The flags on the stored data show what that means:

- Acquisitions. Lowe's spent $10,088m on acquisitions in FY2026 (the year
  ended January 2026): receivables went from $94m to $1,090m (DSRI 11.24)
  and assets that are neither current nor PP&E grew from $5,095m to
  $14,827m (AQI 2.32). Buying a business with trade customers looks, to the
  formula, like booking sales nobody paid for.
- Fast growth. Micron's revenue went from $37,378m to $133,188m (SGI 3.56)
  and NVIDIA's rose 65% (SGI 1.65). Beneish's sales growth index treats
  growth itself as a risk factor, because growing companies are under
  pressure to keep growing.
- Accounting changes. TJX and Costco are flagged on fiscal 2020, the year
  operating leases came onto their balance sheets (no lease liability is
  stored for fiscal 2019, $9,228m and $2,789m for fiscal 2020): the new
  right-of-use assets are neither current assets nor PP&E, so AQI jumped to
  9.79 and 4.49.

So a flag says which lines to read in the 10-K (the highlighted indices),
not that anyone manipulated anything, and a score below -1.78 is not a
clean bill: the model sees only what the statements show.

**How it is checked.** Twenty-seven dbt schema tests on `quality_scores`: one
row per company and fiscal year and one for every stored year, the score
equal to the sum of its signals and the count equal to the signals present
(so "6 of 7" can never be stored as "6 of 9"), each signal recomputed from
its stored measures, a signal NULL exactly when it has a reason, gross margin
equal to mart.ratios', the variant following the SIC code and finance
filers getting no Z with the reason, Z equal to the weighted sum of its
terms, the zone matching the cut-offs, the market value using a close no
later than the filing date, the accrual ratios, each Beneish index NULL
exactly when it has a reason, the M-score equal to the published
coefficients times the indices plus the constant within 1e-9, the flag at
-1.78 and no index for a finance filer. The evaluation suite recomputes
every signal, measure, term, zone, accrual ratio, Beneish index, M-score and
flag of all 999 rows from the raw SEC figures, cover-page counts, closes and
splits in separate Python (`quality` family, 37,962 values).
`tests/test_quality.py` works Coca-Cola and Netflix by hand as above, with
each input checked against the SEC file, and runs the mart's SQL on made-up
companies for every boundary: each change exactly zero, an unchanged and a
one-share-larger count, a split between the counts, a missing prior year, a
score of 5 of 7, Z exactly on 1.81 and 2.99 and Z'' on 1.10 and 2.60,
finance and missing SIC codes, a 10-K filed on a Saturday and one with no
close in the 5 days before it, each Beneish index at a zero or missing
denominator and an M-score just either side of -1.78.

### Working capital: how long cash is tied up in the business

A company pays for its stock before it sells it, and often sells on credit,
so cash goes out before it comes back. Suppliers often wait to be paid too,
which works the other way. Three counts of days measure this, and the cash
conversion cycle nets them:

    days sales outstanding (DSO)     = average receivables / revenue         x 365
    days inventory outstanding (DIO) = average inventory   / cost of revenue x 365
    days payables outstanding (DPO)  = average payables    / cost of revenue x 365

    cash conversion cycle = DSO + DIO - DPO

Read in plain words: stock sits on the shelf for DIO days, a sale waits DSO
days for the customer to pay, and the company waits DPO days before it pays
the supplier. The cycle is the number of days between paying the supplier
and being paid by the customer, the days the company has to fund itself.
Receivables are divided by revenue because they are sales not yet collected;
inventory and payables by cost of revenue because both are carried at what
the goods cost. "Average" is the mean of the balance at this year end and at
the last one, as for ROE, so a year with no stored year before it has no
value. A growing company needs more working capital every year; that is the
working capital line in the DCF's reinvestment (section 8), and this is
where you see why.

A cycle below zero means the suppliers are paid after the customers have
paid: the suppliers fund the stock and the receivables, and growth brings
cash in rather than using it. On the latest fiscal year 8 of the 36
companies with a cycle are below zero, led by Apple (-66.3 days: customers
pay in 31.9, stock is held 15.1 and suppliers wait 113.2), Amazon (-42.2),
Procter & Gamble (-40.9) and Microsoft (-33.4). The longest cycles are
drugmakers and chipmakers that hold months of stock: Eli Lilly 290.7 days,
Arista 233.2, Texas Instruments 224.2. The median is 49.9 days.

Walmart and Costco are the textbook case of suppliers funding a retailer,
and on these definitions they come out close to zero rather than below it:
Walmart's fiscal 2025 cycle is 3.6 days and Costco's fiscal 2025 2.1 days
(0.9 in fiscal 2026). Both collect in about four or five days and turn their
stock in under six weeks, and both take as long to pay their suppliers as
the stock stays on the shelf, so their suppliers fund nearly all of it.

Worked example, Walmart fiscal 2025 (the year to 31 January 2025; USD
millions from its 10-K, accession 0000104169-25-000021):

    DSO = (9,975 + 8,796) / 2   / 680,985 x 365 =  5.0 days
    DIO = (56,435 + 54,892) / 2 / 511,753 x 365 = 39.7 days
    DPO = (58,666 + 56,812) / 2 / 511,753 x 365 = 41.2 days
    cycle = 5.0 + 39.7 - 41.2 = 3.6 days

Coca-Cola's fiscal 2025 is worked line by line in WORKED_EXAMPLE.md, step
16: 25.2 + 90.8 - 110.3 = 5.7 days.

Which lines are read. The three balance sheet lines are new concepts in the
dictionary, chosen by scanning every us-gaap tag the 100 companies used in
their annual reports since fiscal 2024, not from the taxonomy (concepts.py
lists the counts): accounts receivable (AccountsReceivableNetCurrent, then
ReceivablesNetCurrent, which Walmart and Costco use for their "Receivables,
net", then two broader receivables lines), inventory (InventoryNet, then a
utility's PublicUtilitiesInventory) and accounts payable
(AccountsPayableCurrent, then the trade payables tag, then the tag of an
unclassified balance sheet). The combined "accounts payable and accrued
liabilities" tag is left out on purpose: Coca-Cola's balance sheet line of
that name is $14,813m, of which only $5,649m is owed to suppliers; with it
Coca-Cola's DPO would be 2.6 times longer. The three lines are not core
concepts: a bank, an insurer or a software company may have no such line,
and a missing one does not count against coverage.

When there is no value. Each of the three is "not available" with the reason
when a line is missing ("no inventory tagged at the end of FY2025", "no
FY2015 balance sheet stored for the opening receivables"), and the cycle is
"not available" when any of the three is. A company with no inventory line
has a DSO and often a DPO but no cycle: its inventory is not taken to be
zero. On the latest year that is 22 companies, most of them software,
internet and payment companies (Alphabet, Meta, Visa, Salesforce), and also
railways, AT&T and Waste Management, whose materials and supplies are not
tagged as inventory. 15 more companies hold
inventory but do not tag a cost of revenue line (GE Aerospace, RTX, Disney,
Verizon, among others), so they have no DIO or DPO. Banks, insurers and real
estate companies (SIC 6000 to 6799, 24 of the 100) get none of the three,
with that reason: what they tag as receivables and payables are loans,
premiums and broker balances, not trade credit, as for the Altman Z-score.
On the latest fiscal year 73 companies have a DSO, 36 a DIO, 50 a DPO and 36
a cycle.

The scan turned up one wrong input elsewhere. Caterpillar tags two cost of
revenue lines, and the one the dictionary used to try first held $33m for
2024 against the $40,199m "Cost of goods sold" its income statement prints;
its gross margin read 99.9% from 2022 and its inventory would have been
184,668 days. The dictionary now tries CostOfRevenue first; of the 100
companies only Caterpillar (2022 to 2025) and CVS (2016 and 2017, its
"Cost of revenues") tag the two with different values, and in both
CostOfRevenue is the line the income statement prints.

Where it shows. The Company view's ratio table has four rows under the
ratios, DSO, DIO, DPO and the cycle by fiscal year, each cell with its
formula and the tag and accession of every line behind it in its tooltip,
or the reason it is missing. A Working capital card draws the three over
every stored year: DSO and DIO as bars above zero, DPO as a bar below zero
and the cycle as a line, with a 'Show data' table. The screener has a cash
conversion cycle column and a range filter on the latest fiscal year (it has
no TTM or calendar-year version, since it is measured on fiscal year-end
balances).

**How it is checked.** Fourteen dbt schema tests on `working_capital`: one
row per company and fiscal year and one for every stored year, each value
NULL exactly when it has a reason, each of the three equal to its formula on
the row's own inputs, the cycle equal to DSO + DIO - DPO, the opening
balance equal to the previous year's closing balance, none for finance
filers, and accepted ranges of 0 to 1,000 days for DSO, DIO and DPO and
-365 to 1,000 for the cycle. The evaluation suite recomputes every value and
average of all 999 rows from the raw SEC figures in separate Python
(`working_capital` family), the benchmark recomputes them again from the
extract and reports how many companies have each line, and
`tests/test_working_capital.py` works Coca-Cola and Walmart by hand from
their 10-Ks, checks every input against the SEC file and the printed 10-K
text, and runs the mart's SQL on made-up companies for each rule: the first
year, a gap year, a missing line, a revenue or cost of zero, a negative
cycle and the edges of the finance SIC range.

**What it cannot say.** Year-end balances can be managed: a company can
collect hard or delay payments just before the year end, and a retailer's
year end is often after the holiday season, when its stock is lowest. The
average of two year ends does not see the seasons in between. Days are
comparable within an industry, much less across them: a software company's
DSO of 90 days is billing a year ahead, not slow collection.

### Where the cash went: capital allocation and shareholder yield

The valuation says what a business is worth; it does not say what
management did with the cash. That is one of the first questions an analyst
asks: does the company reinvest in itself, buy other companies, pay down
debt, or hand the cash back to its owners? The cash flow statement already
holds most of the answer, and the Capital allocation card lays it out.

Each fiscal year's operating cash flow (the cash the business itself
produced) is split into seven parts that add up to it exactly:

    operating cash flow = capex + acquisitions + dividends + buybacks
                          + debt repaid (net) + added to cash + other

- capex: cash spent on property, plant and equipment;
- acquisitions: cash paid for businesses bought, after the cash they held;
- dividends and buybacks: cash returned to the owners;
- debt repaid (net): the debt repaid less the debt raised in the year. It is
  below zero in a year the company borrowed more than it repaid: borrowing
  was then a source of cash, not a use;
- added to cash: the last line of the cash flow statement, below zero when
  the company ran its cash balance down;
- other: everything the six lines do not name, worked out as operating cash
  flow less the six. Cash received for new shares, investments bought and
  sold, assets sold, taxes paid on shares withheld from employees, exchange
  rates and any line the company tags with its own name end up here.

The "other" line is a residual on purpose: it is what makes the parts add
up to the statement, and the card shows it hatched rather than hiding it.
It is large when a company moves a lot of cash in and out of securities, or
prints a line under its own tag.

Worked example, Apple fiscal 2025 (the year to 27 September 2025, USD
millions, from the fiscal 2025 column of its fiscal 2026 10-K, accession
0000320193-26-000026):

    operating cash flow                                  111,482
    capex                                                 12,715
    acquisitions (no such line)                                0
    dividends                                             15,421
    buybacks                                              90,711
    debt: issued 4,481, repaid 10,932, commercial
          paper (2,032): net issued (8,483), so repaid     8,483
    added to cash                                          5,991
    other = 111,482 - 133,321                            (21,839)

Apple handed back 106,132 to its owners, 95% of its operating cash flow,
and still paid down 8,483 of debt and added to its cash. The negative
"other" says where the extra came from: it sold and redeemed 53,797 of
marketable securities and bought only 24,407. A business student can check
this against the 10-K line by line; the test does
(`tests/test_capital_allocation.py`).

Coca-Cola's fiscal 2025 split (10-K accession 0001628280-26-010047): of
operating cash flow of 7,408, capex took 2,112, dividends 8,779 and
buybacks 746; it issued 13 more debt than it repaid and drew its cash down
by 478, and "other" is (3,738), mostly businesses and investments it sold
and the 1,338 it received for a minority stake in a subsidiary. Dividends
were larger than the year's operating cash flow, in the year Coca-Cola paid
the $6,173 million contingent consideration for fairlife (March 2025, as its
10-K says); over ten years
(fiscal 2016 to 2025) dividends took 78.1% of Coca-Cola's operating cash flow and
capex 19.0%. Coca-Cola's own "Acquisitions of businesses, equity method
investments and nonmarketable securities" (461) is tagged with its own
extension, so it counts as zero under acquisitions and sits in "other".

How the debt line is read. No single tag says "net debt issued"; companies
print one to six debt lines under overlapping tags. The rule, written from a
scan of the 100 companies' filings and their printed cash flow statements,
takes each printed line once: long-term issues and repayments,
commercial paper (net, or issued less repaid), other short-term borrowings,
lines of credit, convertible notes, and secured and unsecured debt where the
company has no general debt line. Within one line the first tag with a value
is used. Two traps it avoids: Apple tags its net commercial paper line and,
from its debt note, the same amount split by maturity, which would count it
twice; Verizon's long-term borrowings tag already includes its asset-backed
borrowings, which it also tags apart. Only tagged lines are read: the debt
on the balance sheet is never used to fill a gap.

A missing line counts as zero, and is named. A company that buys no
businesses has no acquisitions line, and many have no share issuance line.
In the split such a line counts as zero (any cash under it is in "other"),
and the hover and the table list every line the 10-K did not tag that year.
Operating cash flow itself is never assumed: a year without it has no split.

Banks, lenders, brokers, exchanges and asset managers (SIC 6000 to 6299,
15 of the 100) get no split, with the reason. Their operating and financing
cash flows carry customers' money: a bank's deposits are financing cash
flows (JPMorgan's financing section brought in $269,533m in fiscal 2025),
and an exchange's margin deposits move through it too. Insurers and real
estate trusts keep their split.

The shareholder yield is what the owners received in the year over what
their shares were worth:

    shareholder yield = (dividends + buybacks - cash from shares issued)
                        / market value of equity

The market value is the close at the month end nearest the fiscal year end
(at most 31 days away) times the shares on the latest cover page filed by
then, from the valuation history (section 4). Apple's year ended on 27
September 2025, so its close of 30 September is used: $254.63 x 14,840.4m
shares = $3,778,809m, and (15,421 + 90,711 - 0) / 3,778,809 = 2.8%.
Coca-Cola: (8,779 + 746 - 313) / 300,725 = 3.1%. Dividends alone give the
dividend yield (0.4% for Apple); the shareholder yield adds buybacks, which
for many companies are the larger part, and takes off the shares issued to
employees, which dilute the owners as buybacks concentrate them. It can be
negative when a company issues more shares than it buys back and pays out.

On the latest fiscal year 85 of the 100 companies have a split and 98 a
shareholder yield (Amazon and Berkshire Hathaway tag no dividends, buybacks
or shares issued in fiscal 2025). The median shareholder yield is 2.8%, the
highest are Comcast (11.1%), HCA Healthcare (10.1%) and Citigroup (8.9%),
and 7 companies are below zero. Across the 85 companies with a split, the
latest year's operating cash flow went 41.3% to capex, 5.2% to
acquisitions, 16.8% to dividends and 23.7% to buybacks; they borrowed a net
9.5% of it and added 7.1% to cash, and "other" took 15.4%. The median
company leaves 11.8% of its operating cash flow in "other".

Where it shows. The Company view's Capital allocation card has three
charts, each with a 'Show data' table: a bar per fiscal year with the uses
stacked above zero and the other sources below it, operating cash flow
marked as a diamond (the stack above zero less the stack below); the
ten-year totals of each part as a share of the ten-year operating cash
flow, which add up to 100%; and the dividend, buyback, issuance and
shareholder yields over time. Every bar's tooltip names its tag and
accession. The screener has a shareholder yield column and filter and the
Compare tab a shareholder yield row, both on the latest fiscal year.

**How it is checked.** Seventeen dbt schema tests on `capital_allocation`
(one warn-only: General Electric tags its 2016 buyback of $22,581m with a
minus sign, kept as filed and listed for review), among them: the parts add up to operating cash flow within a dollar in
every row with a split; each named bar is its tagged line (or zero when the
line is untagged and named); the yields follow their formulas; the market
value is the one at the nearest month end; no split for banks, brokers and
exchanges. The evaluation suite recomputes every bar and yield of all 999
company-years in separate Python from the raw SEC figures (`capital_allocation`
family; the debt line recomputed from the raw debt tags by its rule), the
benchmark does it again from the extract, and the view trace matches every
bar, diamond, yield point, hover and sentence on the card to its row.
`tests/test_capital_allocation.py` works Apple's and Coca-Cola's fiscal
2025 by hand from the cash flow statements printed in their 10-Ks, checks
each debt rule on the company it was written for, and runs the mart's SQL
on made-up companies for each rule.

**What it cannot say.** The split shows where the cash went, not whether it
was well spent: a buyback at a high price or an acquisition that later
fails looks the same here as a good one. Stock-based pay is not cash, so a
company that pays its staff in shares and buys them back shows the buyback
but not the pay (the DCF counts stock pay as a cost, section 8). A line a
company prints under its own tag counts as zero and sits in "other":
Microsoft's acquisitions, including $69,132m for Activision Blizzard in fiscal 2024, are on
such a line. And one year is noisy: the ten-year totals are the better
guide to a company's habits.

## 4. Market multiples

These use today's price as well as the filings (section 8 applies the same
multiples of a company's peers to value it, in the football field):

- **Market cap** = latest close x shares outstanding. The share count comes
  from the cover page of the latest 10-K or 10-Q (for a company with more
  than one class of shares, the classes added up as explained below).
- **Enterprise value (EV)** = market cap + debt - cash: roughly what it would cost
  to buy the whole business, debt included, net of the cash you would get.
- **P/E** = price / diluted earnings per share of the latest fiscal year.
- **EV / EBIT** = enterprise value / operating income. It compares companies
  regardless of how much they borrow.
- **FCF yield** = free cash flow / market cap.

The close is always in today's shares (Yahoo restates past closes after a
split), so a share count or EPS filed before a later split is first put in
today's shares: EPS divided by the split ratio, the share count multiplied by
it (section 7 works Booking's 25-for-1 split). For the companies without a
split since their filings, which is all but five, nothing changes.

Worked example, Apple at the close of 21 December 2026 ($342.01) with
14,532,182,000 shares: market cap $4,970,152m; plus debt $68,208m long-term +
$9,906m term debt due within a year + $1,997m commercial paper, less cash
$36,305m, gives EV $5,013,958m; divided by FY2026 operating income $158,063m,
EV/EBIT = **31.7x**.

### Companies with more than one class of shares

Some companies issue two or more kinds of common stock. They usually differ
in votes (Alphabet's founders hold class B shares with ten votes each) and
sometimes in money. The cover page of the 10-K then gives one count per
class, and in the XBRL file each count is tagged with the class it belongs
to. The SEC's company facts file, which the rest of the project reads, keeps
only facts that describe the company as a whole, so it drops all of them:
for 15 of the 100 companies (Alphabet, Meta, Visa, Mastercard, Berkshire
Hathaway, Palantir, AppLovin, Interactive Brokers, Cloudflare, CME, Airbnb,
Comcast, UPS, Carvana and Simon Property) it holds no share count at all.
Without one there is no market cap, so no EV/EBIT, FCF yield, valuation
history or market weight in the WACC.

`share_classes.py` reads each class from the filing's own XBRL file
(every 10-K and 10-Q since 2016, 579 filings) and adds the classes up. How
they add up depends on what each share is entitled to, and each company's
rule quotes the sentence of its 10-K it rests on:

- **Equal rights, added as filed.** When the filing says the classes have
  identical dividend and liquidation rights (they differ only in votes), a
  share of each is worth the same, so the count is the plain sum. Alphabet's
  10-K cover: 5,822 million class A + 837 million class B + 5,438 million
  class C = **12,097 million shares**. Twelve of the 15 work this way.
- **A fixed ratio.** A Berkshire Hathaway class A share converts into 1,500
  class B shares and gets 1,500 times the dividend. The stored price is the
  class B price, so the count is in class B shares: 511,820 class A x 1,500 =
  767,730,000, plus 1,389,605,139 class B = **2,157,335,139** on the FY2025
  10-K cover.
- **A published conversion rate.** Visa's class B and C shares convert into
  class A at rates printed in each 10-K and 10-Q and tagged in the same file
  (class C at 4.0000; class B-1 at 1.5400, B-2 at 1.4924, B-3 at 1.4773 on 30
  September 2026; the B rates fall each time Visa pays into its litigation
  escrow). The count is in class A shares, the stored price:
  1,724,473,215 + 2,180,148 x 1.5400 + 486,669 x 1.4924 + 60,589,871 x
  1.4773 + 9,080,220 x 4 = **1,854,387,244**. The rate used is always the one
  the same filing tags, so an older count uses the rate of its own day.
- **No economic claim, counted as zero.** Carvana's class B shares carry
  votes but no dividends and nothing in a liquidation; their holders own the
  business through units of a subsidiary, which the bridge already counts as
  a minority interest. Counting those shares as well would count that claim
  twice.

If a filing has a class the rule does not cover, or a Visa filing tags no
rate, that filing gives no count, rather than a guessed one. The Company
view lists each class, its factor and the sum under the DCF (or residual
income) card, and the downloaded workbook's Sources sheet has one line per
class with its accession and file. The evaluation suite traces every summed
count back to the rows of the filing's XBRL file (4,095 checks).

### The company against its own past: valuation history

"Coca-Cola trades at 27 times earnings" means little alone. One standard
check is to set it against the company's own past: is that high or low for
this business? The Company view's **Valuation history** card draws P/E,
EV/EBIT or EV/revenue at every month end of the ten stored years, with the
company's own median, the band where the middle half of its month ends lie
(the 25th to 75th percentile), and the latest value marked with its
percentile in that history (0 the cheapest month end, 100 the dearest).

**The trap: using numbers nobody had yet.** A multiple at 30 April 2025 has
to be worked out from the close that day and only the filings public that
day. The stored figures cannot simply be reused, for two reasons:

- A company files its quarter a month or more after the quarter ends.
  Coca-Cola's quarter to 28 March 2025 was filed on **1 May 2025**, one day
  after the April month end. On 30 April nobody knew it yet.
- The stored figures keep the latest filing's value (section 2), and next
  year's 10-Q repeats each quarter as a comparison, sometimes restated. Using
  that value at an earlier date would give the past knowledge it did not have.

So the project keeps every value each figure has had and the day it became
public (`point_in_time.py`): for each date the company filed a 10-K or 10-Q,
it reruns the same rules as section 2 on only the facts filed by that day,
and notes each figure the first time it appears and each time its value
changes. The `multiples_history` table then takes, at each month end, the
latest value of each figure filed on or before that day (an "as-of" join on
the filing date). The tests check that Coca-Cola's quarter filed on 1 May is
not used on 30 April, and is used if the same filing is dated 30 April.

**Which twelve months.** The trailing twelve months to the latest quarter
filed by that day (section 3), when its four quarters join up; before four
quarters are filed (the stored 10-Q figures start with quarters of 2021),
the latest fiscal year from the 10-K. Coca-Cola's points switch to TTM at
the end of February 2022.

**Which share count.** The cover-page count of the latest 10-K or 10-Q
filed by that day. The close is in today's shares (Yahoo restates past
closes after a split), so a count dated before a later split is multiplied
by that split. Walmart in January 2024: the close is $55.08 (a third of the
price that day, because of the 3-for-1 split on 26 February 2024) and the
count is the 10-Q's 2,692,233,703 shares from before the split, so it is
multiplied by 3.

**Worked by hand: Coca-Cola, two month ends** (the arithmetic is in
`tests/test_multiples_history.py`):

| | 30 April 2025 | 30 May 2025 |
|---|---|---|
| Close | $72.55 | $72.10 |
| Latest quarter filed | Q4 2024 (10-K of 20 February) | Q1 2025 (10-Q of 1 May) |
| TTM net income | 3,177 + 2,411 + 2,848 + 2,195 = $10,631m | 2,411 + 2,848 + 2,195 + 3,330 = $10,784m |
| Shares (cover page) | 4,301,000,395 (10-K) | 4,304,266,738 (10-Q) |
| Split factor | 1 (no split since 2012) | 1 |
| Market cap | $312,038m | $310,338m |
| P/E = market cap / net income | **29.4x** | **28.8x** |

P/E here is market cap over net income rather than price over EPS, because
quarterly EPS does not add up to a year. EV/EBIT and EV/revenue use the same
enterprise value as section 4 (debt and cash at the same quarter end; the
other claims from the latest 10-K).

**Not available.** A loss gives no P/E (a negative P/E is not "cheap"), an
operating loss no EV/EBIT, and a missing line or share count none either; the
point is a gap in the line, with the reason in its hover and in "Show data".
Companies with several share classes use the sum of their classes filed by
that day, each on its own filing's basis.

**How to read the card.** Coca-Cola's P/E at the latest close is 27.3x, the
46th percentile of its 119 month ends with a value; the median is 27.7x and
the middle half lies between 25.2x and 30.5x: about where it has usually
been. Twelve month ends from February 2018 to January 2019 sit far above the
rest (up to 171.9x) because
the US tax reform charge cut FY2017 net income to $1,248m; the chart stops its
axis above the band and says so, and the values are in "Show data". Across
the 95 companies with at least a year of P/E history and a P/E today, 55 are
below their own median and 40 above.

What it does not say: a multiple below its past can be right (slower growth,
higher interest rates, a business that has changed). It is one cross-check
beside the DCF and the peers, not a forecast.

### Warranted multiples: what a company's own figures would justify

Comparing a company with the median multiple of its peers treats them all as
alike. They are not: a business that earns more on its capital and grows
faster should sell at a higher multiple. A regression makes that adjustment
explicit. It looks at all the companies at once, finds the straight-line
rule that best links the multiple to those figures, and then asks what the
rule says for each company. That answer is the **warranted** multiple.

1. **Two rules.** EV/EBIT is explained by ROIC and revenue growth; P/E is
   explained by revenue growth and payout (dividends paid / net income).
   Each is fitted once on the latest fiscal year and once on the TTM.
2. **Who is in.** The 76 non-finance companies, less any whose multiple is
   missing, negative (a loss) or more than eight interquartile ranges beyond
   the quartiles, or whose ROIC, growth or payout is missing. Everyone left
   out is stored with the reason. On the fiscal year Tesla (349.55x) and AMD
   (214.75x) are past the EV/EBIT limit of 142.2x; CrowdStrike, Intel,
   Cloudflare and Snowflake made an operating loss.
3. **Least squares.** The rule chosen is the one with the smallest sum of
   squared misses. The app works it out in numpy, and SQL and a third
   separate program must give the same coefficients.
4. **How good is the rule?** **R-squared** is the share of the differences
   between companies that the rule accounts for: 0 is none, 1 is all. A
   **standard error** says how uncertain a number is; a slope smaller than
   about twice its standard error cannot be told from zero.

The rule for the latest fiscal year, with ratios as fractions (10% is 0.10):

    EV/EBIT = 28.72 - 0.56 x ROIC - 2.43 x revenue growth      (50 companies)
    P/E     = 32.28 + 7.73 x revenue growth + 9.09 x payout    (66 companies)

**Coca-Cola, FY2025.** ROIC is 16.77%, revenue growth 1.87% and payout
$8,779m / $13,107m = 66.98%.

    warranted EV/EBIT = 28.718 - 0.5637 x 0.1677 - 2.4262 x 0.0187 = 28.58x
    residual          = 31.45x actual - 28.58x = 2.88x (before rounding)
    enterprise value  = 28.578 x $13,762m operating income = $393,289m
    less net claims   = $393,289m - $33,726m = $359,563m
    per share         = $359,563m / 4,301.9m shares = $83.58

    warranted P/E     = 32.275 + 7.7332 x 0.0187 + 9.0889 x 0.6698 = 38.51x
    residual          = 30.52x actual - 38.51x = -7.99x
    per share         = 38.508 x $3.04 diluted EPS = $117.06

A positive residual means the company trades above what the rule gives it, a
negative one below. The close is $92.78, between the two values.

**Read it with care: the rule is weak.** R-squared is 0.011 for EV/EBIT and
0.023 for P/E, so the figures account for 1% and 2% of the differences
between companies. The slope on ROIC is even slightly negative, which is not
what theory says, but its standard error (1.02) is larger than the slope
itself, so it cannot be told from zero. The warranted multiple is therefore
close to the average company's, and a residual is not a sign that a share is
cheap or dear. Two companies do much of the damage. McKesson has almost no
invested capital, so its ROIC is 1,348%, and Micron's revenue grew 256%; a
straight line has to bend towards such far points. They are kept, because
the outlier rule looks at the multiple only, not at the other figures.
Without them R-squared rises to 0.142 for EV/EBIT, and to 0.184 for P/E
without Micron; the benchmark prints both versions.

A payout is 0 when a company tags no dividends and no ex-dividend date is
stored for that year. The 10-Q data has no dividends line, so the TTM payout
is the dividends per share that went ex in the four quarters times the
shares, over TTM net income.

`tests/test_warranted.py` works a toy set of five companies by hand
(intercept 3, slopes 50 and 60, R-squared 1 - 6/74) and checks who is left
out and why.

## 5. Price data checks

The app does not change prices, but it checks them and records what it finds:

- **Gaps:** stocks do not trade at weekends or on holidays, so the check counts
  the business days missing between two rows, with business days taken from
  the bond market's holiday calendar (section 8, "Which day's yield"): a
  weekend or a holiday is never missing. Two or more missing days are a gap. One is allowed because
  the stock exchange keeps a slightly different calendar: it closed on Good
  Friday 2021, 2023 and 2026 and on 9 January 2025 (President Carter's day of
  mourning) while the bond market opened, and those four days are the only
  missing ones in ten years of stored closes. Crypto trades every day, so any
  missing day is a gap.
- **Jumps:** a move of more than 40% in a day with no split to explain it is flagged.
- **Splits:** Walmart split 3-for-1 on 26 February 2024. The check confirms the
  stored prices are already adjusted, so the chart shows no false 67% drop.
  Across the 100 companies, over ten years, it finds 41 split events in 25
  companies, every one already adjusted, including Apple's 4-for-1 of August
  2020, Booking's 25-for-1 of April 2026, GE's 1-for-8 reverse split of 2021
  and the fractional ratios Yahoo uses for spin-offs (GE, RTX, Merck, IBM,
  AT&T, S&P Global, Comcast) and Southern Copper's stock dividends. It flags
  seven jumps (AppLovin's +46% on 7 November 2024, Carvana's +43% on 24 March
  2020 and five days for Carvana in 2022 and 2023) and no gaps.

### Dividends, and price return against total return

The same Yahoo request that brings the prices and splits also brings each
cash dividend (`events=div|split`): the **ex-date**, the first day the shares
trade without the right to the next dividend, and the cash per share. They
are stored in `raw.dividends` with the request's address and date: 3,149
dividends of 85 of the 102 stocks and funds over ten years. The other 17
paid none in the stored years (Amazon, Berkshire Hathaway, Tesla, Netflix,
AMD and Uber among them), and crypto pays none. Yahoo states each amount on the
same basis as the split-adjusted closes: Apple paid $0.82 a share in May
2020, before its 4-for-1 split, and the stored amount is $0.205. AT&T is the
one exception found: Yahoo shows its dividends before the WarnerMedia
spin-off of April 2022 as paid ($0.52 a quarter) while it divides its closes
before that day by 1.324, so the project divides those dividends by 1.324
too and keeps Yahoo's figure beside it.

A price change, the close now over the close then, is the **price return**.
Someone who owned the shares also received the dividends. The **total
return** counts them as if each were spent on more of the same shares at
the close of its ex-date, the day the price drops by about the dividend:

    total return on day t = (close_t + dividend_t) / close_(t-1) - 1

and an index that starts at 1 and is multiplied by 1 + that return every day
(`mart.total_return_index`, a dbt model). On a day with no dividend the
dividend is 0 and the day's total return is the price return. A missing
dividend row therefore gives the price return, never a return of -100%.

**Worked example, Coca-Cola from 31 August to 30 November 2026.** The close
went from $88.67 to $95.94, and one dividend of $0.53 went ex on 15
September, when the close was $88.71.

- Price return: 95.94 / 88.67 - 1 = **+8.20%**.
- Each day's factor can be written close_t / close_(t-1) x (1 + dividend_t /
  close_t). Over the quarter the closes cancel down to 95.94 / 88.67, and the
  dividend day adds 1 + 0.53 / 88.71 = 1.00597.
- Total return: 1.08199 x 1.00597 - 1 = **+8.85%**.

The dividend added 0.65 points in one quarter. Coca-Cola's four dividends
of 2026, $2.12, are 2.3% of its last close ($92.78); Verizon's $2.81 are
5.5% of its $50.86. Leaving them out understates what an owner earned by
about that much every year.

**Checking the dividends against the 10-Ks.** The stored dividends come from
the price source, so the project checks them against the cash flow statement
(`python -m equity_desk.dividends`): for each fiscal year, each dividend per
share times the cover-page share count dated on or before its ex-date should
come within 5% of the dividends paid the 10-K tags. Coca-Cola's fiscal 2025:
four dividends of $0.51 times 4,301.0m, 4,304.3m, 4,303.7m and 4,301.6m shares
give $8,777m, against $8,779m in the 10-K, 0.02% apart. Over the 675
fiscal years of 83 companies whose whole year the prices cover, 556 come
within 5%. Each of the other 119 is listed with a reason: a bank whose
tagged figure includes the dividends on its preferred stock (49), a
dividend going ex in the last weeks of one year and paid in the next (20),
Lilly's 50 million shares in an employee benefit trust, which the cover count
includes but whose dividends go back to the company (8), no stored dividend
in a year the 10-K tags one (2, Carvana 2018 and T-Mobile 2017), two
dividends a few days apart in Southern Copper's 2019 (1), and 39 that the
stated rules do not explain (Blackstone, whose tagged figure is 1.75 to 2.06
times the per-share dividend times its common shares, and four Costco years
around its special dividends among them).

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

### Testing a rule on past prices

Under the price chart, "Test this rule" asks one question of the past: had
someone followed an indicator rule on this symbol, paying costs, where would
$10,000 have ended, against simply holding? It is a simulation on stored
prices. No broker is connected, no order is placed, and it does not say what a
rule reads today.

**The four rules.** Each says "enter" or "leave" at a day's close: the close
above its 50-day average; the 20-day average above the 50-day; RSI below 30
until it is above 70 (both levels can be changed); MACD above its signal line.
You are either in the stock or in cash. No short selling and no borrowing.

**When things happen.** A rule needs the day's close, so nobody could have
bought at that close. The order is filled at the next stored open. Using the
same close would let the test see a price before acting on it, the most common
way a backtest flatters itself (look-ahead). The tests replace every price
after a day with random ones and check that no decision up to that day changes.

**What it costs.** 10 basis points (0.10%) of the value at each purchase and
each sale, a setting you can change. A dividend is added to cash on its
ex-date if the units were held at the close before.

**How much is bought.** The size comes from the stop, not from a feeling. The
average true range (ATR, 14 days, Wilder's smoothing) is how far the price
usually travels in a day, overnight gaps included. The stop sits 2 ATRs under
the purchase price, and the number of units is chosen so that a sale at the
stop loses 1% of equity:

    units = 1% x equity / (2 x ATR)

A jumpy stock gets a small position, a calm one a larger one, never more than
the cash held.

**What stops it.** If the price trades down to the stop, the position is sold
at the stop. If the market opens below the stop, the sale is at that open,
which is worse: the stop's price was never offered. After a day that closes 2%
or more down, that day's "enter" is refused; the next close starts afresh.
If a close is 20% or more under the highest closing equity, the test ends: the
position is sold at the next open and the money stays in cash. These limits
sit in the code that decides and fills (`rules_backtest.simulate`), so a run
cannot go past them and only report it.

**One trade from signal to ledger.** Trade 10 of Coca-Cola on the first rule:

1. *Signal, 4 January 2018.* The close, $46.08, is above the 50-day average,
   $45.96. Equity is $10,274.36, all in cash, and the ATR is $0.46297.
2. *Size.* 1% of $10,274.36 is $102.74. Two ATRs are $0.92594. 102.7436 /
   0.92594 = 110.961 units.
3. *Purchase, 5 January, at the open of $46.02.* 110.961 x 46.02 = $5,106.43,
   plus a cost of $5.11. The stop is 46.02 - 0.92594 = $45.09.
4. *Held for a month.* The close on 26 January is $48.53, and equity reaches
   $10,547.76. No dividend goes ex in these weeks.
5. *Stop, 5 February.* The day opens at $46.65, above the stop, and trades
   down to $44.41. The position is sold at $45.09: $5,003.69, less a cost of
   $5.00.
6. *Ledger.* Price change 5,003.69 - 5,106.43 = -$102.74, the 1% that was put
   at risk. Costs $10.11. Profit or loss: **-$112.85**. Equity is now
   $10,274.36 - $112.85 = $10,161.51.

**Reading the result.** Coca-Cola on this rule turned $10,000 into $10,524.55
between 9 March 2017 and 20 June 2024, over 63 trades: price changes of
$416.97, plus dividends of $595.02, less costs of $487.44, is $524.55.
Holding it with dividends reinvested gave $18,657.77. The worst fall was 7.0%
for the rule and 37.0% for holding. Both differences have the same main cause:
on average only 24.2% of the money was in the stock, because a 1% risk with a
stop this close buys a small position, and cash earns nothing here. So a
smaller fall is not proof that the rule chose its days well. The test ends in
June 2024 because the last quarter of the prices is kept back (next heading).

Across all 104 stored symbols the first rule ended above holding on 5, and
the other three rules on 8, 5 and 3
(`python -m equity_desk.rules_backtest`). That comparison is itself tilted
towards holding: the companies are large ones chosen in 2026, so the ones that
failed on the way are not in the list.

**When there is no result.** The test needs the rule's averages to be defined
at its first close and at least 252 closes after it. Bitcoin and Ether are
stored from 28 March 2024, so "3 years" and "5 years" show that reason, and
only "All of it" gives a result.

**What it leaves out.** Taxes, the bid-ask spread beyond the cost you set, the
weeks between an ex-date and the payment, and the order of prices within a day:
daily data gives only a high and a low, so a day that touches the stop is always
counted as a sale. A position still open at the last close of the test is sold there, with
its cost, so both curves end in cash. The share of trades that made money is
not shown: a rule can be right often and still lose, and such a number next to
a ticker reads like a tip. Trying the four rules and keeping the best one also
makes that one look better than it is, which the next part deals with.

How it is checked: ten days are worked on paper in
`tests/test_rules_backtest.py`, to the cent, with a dividend, a stop, a gap and a
refused entry. For all 104 symbols and four rules the ledger's price changes,
dividends and costs add up to the change in equity exactly. The view trace
(section 14) plays the default rule again from the raw price files with a second
simulation and compares every day and every ledger cell of the 100 companies.

### Could it be luck? The sealed holdout and 1,000 random rules

Try enough rules on one price history and one of them will look good, whether
or not any of them knows something. The block "Could this be luck?" under the
rule test takes that excuse away. It does four things.

**1. It hides the last quarter of the prices.** Think of a student who has
seen the exam: a good mark then says nothing. So the last 25% of every price
history is sealed. For Coca-Cola that is the last 628 of 2,510 closes, from 21
June 2024. Everything in the rule test, and every setting you try, uses the
first 75% only. When you are done choosing, "Lock this rule and open the
holdout" runs that one rule on the sealed part. The app writes down the
symbol, the rule, its settings and the date before it reads a single sealed
price. A fresh exam works once: open the same symbol again, with any rule, and
the result is labelled "No longer unseen", because by then you may be choosing
with the answer in mind. The record is a small file on your own computer
(`data/rule_tests.sqlite`). It cannot know what you saw elsewhere, and the price
chart above still draws the sealed months.

**2. It lets 1,000 random rules play the same game.** Each random rule is in
the stock for about as many days and makes about as many trades as yours, on
the same prices, with the same costs, stops and limits. Only the timing is
random. If 781 of 1,000 of them do as well as your rule, as for Coca-Cola above
its 50-day average, the rule's timing added nothing. To count as more than
luck, at most 5% may do as well.

**3. It shuffles the days.** Random rules turned out not to be enough. The RSI
rule sells after a rise, so it collects many small gains, and that flatters it:
on 400 made-up price series with no pattern in them at all it landed in the
top 5% of the random rules 72 of 400 times, where 20 would be fair. So your
rule is also run on the same days in 1,000 random orders. Every order has the
same good and bad days and ends at the same price; only a rule that
truly reads the order can do better on the real one. With both hurdles
the RSI rule passed 27 of 400, the other three 1, 2 and 9: within sampling error of 5%,
or below it.

**4. It charges you for trying.** The **Sharpe ratio** is the average daily
return divided by how much the daily returns jump around: reward per unit of
bumpiness. The best of ten useless settings has a better Sharpe ratio than a
single useless one, just as the best of ten coin-flippers has more heads. The
**deflated Sharpe ratio** asks: how sure can we be that the true Sharpe ratio is above
what the luckiest of the settings tried would show? It wants more proof when
more settings were tried, when the history is short, and when the returns have
fat tails or a lean towards large losses. The app counts the distinct settings you
have tried on each symbol. Below 95%, the result is not told apart from luck.

All of it is then done again at twice the cost, since a rule that only works
when trading is cheap is fragile. The card ends in one sentence: whether the
result can be told apart from chance, why, and on how many trades, with a
warning below 30.

The random rules and the deflated ratio ask different things. Most of these
shares rose, so even a random rule made money: the deflated ratio, which only
compares with zero, can be high for a rule whose timing is worthless. The
random rules held the same rising share, so they catch that. A result has to pass both.

**The formulas.** All on daily figures; to print a Sharpe ratio a year it is
multiplied by sqrt(252), or sqrt(365) for crypto.

    SR  = mean of the daily returns / their standard deviation
    p   = (1 + number of draws with SR at or above the rule's) / (1 + 1,000)
    SR0 = sqrt(V) x (0.5772 x z(1 - 1/(N x 2.7183)) + 0.4228 x z(1 - 1/N))
    DSR = Z( (SR - SR0) x sqrt(T - 1) / sqrt(1 - skew x SR + (kurtosis - 1)/4 x SR^2) )

p is worked out against the random rules and against the shuffled orders, and
the larger counts. N is the number of settings tried, V the variance of their
Sharpe ratios, T the number of daily returns, Z the share of a normal
distribution below a value and z the reverse. With one setting tried, SR0 is 0,
and the DSR is what the same authors call the probabilistic Sharpe ratio. The
method is from Bailey and Lopez de Prado, "The Deflated Sharpe Ratio", *Journal
of Portfolio Management* 40(5), 2014.

**One case by hand.** Try the four rules on Coca-Cola at the default settings.
The best is MACD: $10,000 became $10,714.54 before the holdout.

1. Its SR is 0.017786 a day (0.28 a year) on 1,848 returns, with skew -0.449
   and kurtosis 14.09.
2. The four rules' daily Sharpe ratios are 0.011470, 0.004623, 0.009863 and
   0.017786; their standard deviation, sqrt(V), is 0.005423.
3. N = 4: z(0.75) = 0.6745 and z(1 - 1/10.873) = 1.3287. SR0 = 0.005423 x
   (0.5772 x 1.3287 + 0.4228 x 0.6745) = 0.005705.
4. The spread is sqrt(1 + 0.449 x 0.017786 + 13.09 / 4 x 0.017786^2) = 1.0045.
5. (0.017786 - 0.005705) x sqrt(1,847) / 1.0045 = 0.517, and Z(0.517) =
   69.7%. Had it been the only rule tried, SR0 would be 0 and the answer 77.7%.
   Neither reaches 95%.

**What the benchmark found.** `python -m equity_desk.chance` runs the four
default rules on all 104 stored symbols, before the holdout: 416 runs.
7 of the 416 runs pass the 5% test at 10 basis points a side, and 8 at twice
the cost. Luck alone would give about 21, so this is fewer than useless rules
are allowed. Correcting for 416 tests, by the method of Benjamini and Hochberg (the
k-th smallest p must be at most 5% x k / 416) or with N = 416 in the
deflated ratio, leaves none. One run, Apple on MACD, passes everything on its own card
when four settings are counted, and fails once all 416 are: with this many
tries one such card is what luck looks like. 124 of the 416 runs have fewer
than 30 trades. The finding is that these rules show nothing on these
prices that can be told apart from chance. It is not proof that no rule works: a weak
effect would be missed on seven years of data.

**What it leaves out.** Shuffling the days also breaks up calm and rough
stretches, which real prices have. The runs are not independent, since shares
move together, so "about 21" is an average and not a limit. With 1,000 draws p cannot
be below 0.001, so a single excellent run among 416 would need the deflated ratio to
show it. The settings tried are counted in this app only. And the seal is newer
than the rule test: its first version ran on every stored close, so summaries of the default rules
over the sealed months were published before they were sealed, and the
pictures in the README show Coca-Cola's holdout opened.

How it is checked: the paper's own example (0.9004) and a four-return series are
worked by hand in `tests/test_chance.py`. The fast simulation that runs 1,000
rules at once equals the one behind the ledger to the cent. A test
overwrites every sealed price with nonsense and finds nothing on the card
changed; another checks that the opening is on record before the first
sealed price is read. A planted trend passes. The view trace plays the rule and
two of its random rules again for all 100 companies.

### Writing a rule of your own, and a critic that may change it three times

Four fixed rules cannot say what you have in mind. Beside them is a text box:

> buy when the close is above the 100-day average and RSI is below 60, sell when MACD falls below its signal

**Reading the sentence.** A small written grammar (`rule_text.py`) cuts it into
words and looks each one up. It needs no AI model. It knows the close, N-day
averages, RSI, MACD and its signal, the Bollinger bands and the ATR, and the
words that compare them. Press "Read it back" and you see what it understood,
once as a sentence and once as the comparisons the test will make. Nothing runs
until you press "Run this rule".

It never guesses. One word it does not know and the whole sentence is refused,
with the word: "Not understood: 'vwap'." It also refuses

- a rule without a sell condition, because the test would never know when to leave;
- a price target such as "sell at $200": you chose 200 by looking at this chart,
  so of course it fits this chart;
- a question about today, such as "should I buy now?";
- "and" mixed with "or" in one part, which can be read in two ways.

One detail matters. "RSI *is* below 40" can be true for weeks. "RSI *falls*
below 40" is true on one day: at or above 40 at the close before, below it at
this one. Your text is never run as a program; it becomes a small table of
conditions, and the test reads the table. If you have a local Ollama model, a button lets
it suggest a sentence. That sentence goes into the text box and through the
same grammar, and you still have to confirm it.

**The skeptic.** After a run, five questions are asked in this order:

1. Were there fewer than 30 trades?
2. Did it end no higher than buy and hold, after costs?
3. Can it not be told apart from chance (the test above)?
4. Does it fail question 2 or 3 at twice the cost?
5. Did one trade make more than half of the profit?

**The critic.** It looks at the first failure only, and changes one thing by one
step, from a table written beforehand:

| First failure | What is changed | How |
|---|---|---|
| Too few trades | the buy condition that held on the fewest days | easier to meet |
| No better than holding | the sell condition that held on the most days | harder to meet |
| Not told apart from chance | the buy condition that held on the most days | harder to meet |
| Fails at twice the cost | the stop | 1 ATR further away |
| One trade earns most | the sell condition that held on the fewest days | easier to meet |

A step is 10 points of RSI, half or twice the days of an average, 1 point of the
ATR's percentage, the next Bollinger band, MACD against zero instead of its signal (or the
reverse), or "crosses" turned into "is". The old and the new condition stand side
by side. Then the questions are asked again. After three rewrites it stops,
whatever the result.

**Why only three, and why one at a time?** Give a tailor endless alterations and
any suit will fit the customer in the shop, and nobody else. A rule altered
until it fits one price history is the same. So the alterations are few, they
come from a fixed table instead of from looking at what would have worked, and each
one is paid for: every version is counted as a setting tried, and the deflated
Sharpe ratio asks for more proof with each. An idea that was dropped cannot be
handed in again to get three more rewrites. The sealed last quarter is not read
at any point. Opening it is still the separate button, once per symbol.

**One idea from start to end.** Citigroup, "buy when RSI rises above 50, sell when
RSI falls below 40 or the close is below the 50-day average", with no other
setting tried on Citigroup before:

| Version | The one change | Trades | Ended at | Holding | First failure |
|---|---|---|---|---|---|
| 1 | | 48 | $10,302.78 | $12,494.78 | no better than holding |
| 2 | sell below the 50-day average -> 100-day | 24 | $10,040.08 | $12,568.76 | too few trades |
| 3 | buy when RSI rises above 50 -> is above 50 | 46 | $10,092.35 | $12,568.76 | no better than holding |
| 4 | sell below the 100-day average -> 200-day | 32 | $10,337.80 | $10,132.41 | not told apart from chance |

Look at version 4. It ended above holding, and a person adjusting the rule by hand
would stop here and be pleased. But 326 of 1,000 random rules did as well, and
one trade made more than twice the whole profit (the others lost money
together). Part of the gain over holding is not the rule's at all: a 200-day average needs
200 days before the test can start, so this version starts later, on 11
October 2017, and holding from that day earned less. The idea is dropped, and the
list of ideas says what ended it.

**Does the loop let luck through?** `python -m equity_desk.rule_loop` runs ten
ideas on 100 made-up price histories each, 1,000 in all, with no pattern in
them, so every idea that survives is a false one. 1 of 1,000 survives (0.1%), against a
limit of 5%. It was the MACD rule, in its first version. At some point 16
of them passed the chance question; the other four questions stopped the rest. A
test nobody can pass would also score well here, so the same ideas run on 100
histories with a strong trend built in (up 0.5% a day for 125 days, then down):
18 of 100 survive. So the loop can recognise a real pattern, but it also misses
most of them, mainly for too few trades. "Dropped" does not mean "proved wrong".

**What it leaves out.** The loop counts what was tried in this app, not what you read
elsewhere. You can still write a new idea after seeing why the last one failed;
it starts with every earlier setting counted against it. The false pass rate belongs to these ten
ideas at the default settings, and made-up prices have no calm and rough spells.
"Survives" means it passed five questions about the past. It says nothing about
the next month, it is a simulation and it is not advice.

How it is checked: 58 sentences in `tests/test_rule_text.py`, 42 of them refused
with the word that stopped them; the four fixed rules written as sentences give
the same ledger to the last cent on all 104 symbols; one idea is followed by
hand through all five failures in `tests/test_rule_loop.py`. There the database
itself raises an error if a sealed price is read, and the loop runs through.

### The weekly report: three readers, a skeptic, and every idea of the week

Test one idea at a time and you soon remember only the one that worked. The
weekly report puts a week's work on one page, failures included. Build a week
and open it in the app (the Watchlist tab links to the list):

```
python -m equity_desk.weekly_report --week 2024-W18      then /weekly/2024-W18
```

**Three readers who cannot see each other's papers.** If you know that a share
price jumped, you read the company's report more kindly. So each reader gets a
small database of its own (`weekly_inputs.py`), with only its own tables copied in:

| Reader | Sees | Writes |
|---|---|---|
| Price | closes of the watchlist | the week's return with dividends, and the year's volatility and deepest drawdown |
| Fundamentals | figures of 10-Ks and 10-Qs | revenue, operating income and net income of each filing of the week against a year earlier |
| Macro | Treasury yields, G10 series | the yield curve, and the rates, growth and inflation that became known |

A price reader that asked for a filing would be told that no such table exists. Two
more limits are applied while copying. Only what was known by the week's Sunday
goes in, so a 10-Q filed the next Monday is missing, and so is a GDP figure revised
later. And closes from the sealed last quarter of a price history stay out.

The readers are written rules, not a language model. The price reader "points" up
or down when a symbol moved 1% or more. The fundamentals reader points up when revenue
and net income are both above a year earlier, down when both are below. The macro
reader points down for the market when the 10-year yield rose by 0.10 points or more:
money that arrives later is then worth less today (section 8).

**The skeptic** gets their sentences and the results of the week's ideas, and
nothing to look anything up in. Its objections come in a fixed order:

1. a small sample: fewer than 60 daily returns, or an idea with fewer than 30 trades;
2. stale data: the newest value is older than its limit;
3. missing data;
4. two readers pointing in opposite directions;
5. an idea that fails at twice the cost;
6. an idea that cannot be told apart from chance.

**One real week: 29 April to 5 May 2024.** 41 filings came in. Two readers wrote,
without knowing of each other:

- Price: AAPL rose 8.3% over the week.
- Fundamentals: Apple's 10-Q of 3 May shows revenue of $90,753m, down 4.3% from
  $94,836m, and net income of $23,636m, down 2.2%.

Check the second one: 90,753 / 94,836 = 0.957, so 4.3% less. Both are right, and
they point in opposite directions, so the skeptic lists it. That does not say
which one matters more. It says that "Apple had a good week" is not the whole story. The
skeptic's other six objections that week: bitcoin and ether had 38 daily returns each, too
few for a volatility; Japan's 3-month rate and six countries' inflation were out of date;
and some filings lack a line (18 of them operating income, nine of these banks or other finance companies).

**The ideas of the week** come from the rule log. Each gets the same five lines, whether it
survived or not: how it was written, how many versions were tried, what the critic
changed, how the last version ended, and the check that ended it. No idea was run
in 2024, and that week says so in one sentence. The stored week 2026-W53 has
three, run on 1 January 2027: one each on Coca-Cola, SPY and Apple, in 10 versions.
All three were dropped. The SPY idea (in while the close is above its 200-day average)
ended at $12,143.07 after three rewrites; holding SPY throughout ended at $23,915.26.
In that week the price reader has nothing: the newest stored close is of 21 December,
and the report says that instead of filling the space.

**Where every number comes from.** A sentence with a figure ends in a number in
brackets, such as [F70]. It leads to an accession number, a data series or a stored run of the rule
log. Before a report is stored, and again before the page is drawn, each sentence goes
through the source check of the Ask tab. That check compares bare numbers, so the 04 in
a date could vouch for "4.0%". The report therefore also asks that each figure stands
in the source as it is written, with its unit. Change one digit in the
file and you get a page that says what is wrong instead of the report.

With `--reword`, a local Ollama model may put a reader's sentence in other words. The
rewording is thrown away if a number, a citation or a word such as "rose" or "below"
differs. This was tested with a stand-in model that makes such mistakes on purpose; the two
stored weeks were written without a model.

**What it does not do.** It is a study on past prices and not financial advice. It says
nothing about next week. The rules see only what they look for: a company can show a higher
net income because it sold a building. The watchlist is the one you have today,
also when you build a week of the past.

How it is checked: `tests/test_weekly_report.py` has a week made by hand with one surviving
and two dropped ideas, a contradiction and a stale series, and the exact list of
objections it must give. It changes each reader's data and sees that only that reader's sentences
move, and it puts the sealed prices behind a database error. The stored weeks are built again
and must be the same to the last byte (`--check` does this too, and runs in CI).

## 7. The screener

The Screener tab lists all 100 companies with eleven figures from each
company's latest fiscal year (FY2026 for 23 companies, FY2025 for the other 77;
the Year column says which):

| Group | Figures |
|---|---|
| Growth | Revenue growth, revenue CAGR over 3 years, operating and net income growth (TTM only) |
| Profitability | Gross, operating and net margin, ROE, ROIC |
| Leverage | Debt to equity |
| Valuation | P/E, EV/EBIT, FCF yield |

They are the same numbers the Company view shows, read from the same tables.
The **Period** switch above the filters changes all of them to the trailing
twelve months to each company's latest quarter end (section 3), so a screen
compares the same recent year for nearly every company. In that mode P/E is
market cap / TTM net income (a quarter's EPS does not add up), EV/EBIT uses
debt and cash at the latest quarter end, the 3-year CAGR reads "not
available" (it has no TTM version), revenue growth compares with the TTM a
year earlier, and a company with a missing quarter reads "not available"
rather than falling back to its fiscal year. Two growth columns,
operating income and net income growth, exist on the TTM only and read
"not available" on the fiscal year.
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
that says nothing about the company's quality: banks have no gross margin,
and most tag no operating income, so they have a P/E but no EV/EBIT.
Silently dropping every company without a figure would hide them without
saying why. On the latest fiscal year 97 companies have a P/E, 59 an
EV/EBIT and 87 an FCF yield. The 15 companies with more than one share
class (Alphabet, Meta and Visa among them) count here because their
cover-page classes are added up (section 4); before that they had a P/E but
no market cap, so no EV/EBIT or FCF yield.

Worked example: P/E between 0 and 30, missing figures dropped. 49 companies
pass, among them Johnson & Johnson (23.1x) and Microsoft (25.6x); Apple
(38.1x), Coca-Cola (30.5x) and Walmart (44.6x) are among the 48 that fail.
Without the box ticked the list has 52: the 49 plus Airbnb, Berkshire
Hathaway and Visa, which have no diluted EPS for their latest year.

**Splits.** Yahoo restates every past close after a split, so a close is
always in today's shares. A figure a company filed before the split is in
the old shares and has to be put on the same footing. Booking Holdings split
25-for-1 on 6 April 2026, after its FY2025 10-K (filed 18 February 2026)
reported diluted EPS of $165.57. In today's shares that is 165.57 / 25 =
$6.62, so at the $151.22 close of 23 December 2026 the P/E is 151.22 / 6.62
= 22.8x. Dividing the close by the old EPS would give 0.9x, a number that
looks like a bargain and means nothing. The same rule multiplies a
cover-page share count dated before a split by the split ratio. Only splits
after the filing date count: a 10-K filed after a split already reports EPS
in the new shares. Yahoo treats some spin-offs and stock dividends the same
way (S&P Global's 1.057 in July 2026), and so does the app, which is an
approximation for a spin-off.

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
sort, format the table) takes a median 5.0 ms on the machine used for the
benchmark (section 18), measured over 200 refreshes of five different screens.

### The scatter: quality against price

A table is good for looking a company up; it is poor at showing which
company stands apart from the rest. Above the screener's table a scatter
plots the same companies, the ones that pass the filters, on any two of the
screener's columns. It opens on ROIC (vertical: how much profit the business
earns on the money tied up in it) against EV/EBIT (horizontal: what the
market pays for each dollar of operating profit). Top left is high quality
at a low price; bottom right is low returns at a high price. A company far
from its neighbours is worth a closer look, not a buy or a sell.

How to read it:

1. **Every point is one company,** coloured and shaped by its SIC division
   (Manufacturing, Retail trade, Services ...), so the comparison is with
   similar businesses. Click a division in the legend to hide or show it;
   double-click to show it alone. Hover a point for the ticker, both values
   and the formula of each; click it to open the company.
2. **The dashed lines are each division's medians:** a horizontal line at
   the median of the vertical metric, a vertical one at the median of the
   horizontal metric, drawn across that division's points. The median is
   the middle value, or the average of the two middle values when the count
   is even, and needs at least two companies.
3. **A missing value is never a point at zero.** A company without one of
   the two values is counted under the chart with the reason, for example
   "48 not plotted: EV/EBIT and ROIC not available (42), EV/EBIT not
   available (6)", and its ticker is listed. Drawing it at zero would put a
   bank with no operating income line next to genuinely cheap companies.
4. **Log scale for multiples.** Multiples run from about 10x to several
   hundred; on a log scale 10x to 20x is as wide as 100x to 200x. A log
   scale cannot show zero or a negative number (a loss), so with it on those
   companies are counted under the chart too ("EV/EBIT zero or negative").
5. **Very far values.** One company with almost no invested capital can
   flatten the chart: McKesson has negative equity, so its FY2026 ROIC is
   1,348%. The axes stop at the last company within eight interquartile
   ranges of the quartiles (wide enough to keep Apple's 84% ROIC on the
   chart); the companies past that are named under the chart with their
   value, stay in "Show data" and appear with the chart's Autoscale button.

6. **The regression line.** When the two metrics are EV/EBIT with ROIC or
   revenue growth, or P/E with revenue growth, the chart draws the
   one-variable regression line behind the warranted multiples (section 4),
   whatever the filters, with a shaded band: the line's 95% confidence
   interval, not the range where companies should fall. The text under the
   chart gives its equation and R-squared. For EV/EBIT against ROIC that is
   28.3x less 0.006x for each percentage point of ROIC, R-squared 0.007:
   almost no link.

The table has two columns to go with it, "EV/EBIT less warranted" and "P/E
less warranted" (the residuals of the two-variable rules of section 4), each
with a minimum and maximum filter. A company left out of a regression reads
"not available" there.

Worked example, latest fiscal year, no filter: 58 of the 100 companies have
both an ROIC and an EV/EBIT; the other 42 are counted under the chart (41
with neither, one with an EV/EBIT but no ROIC). Four are in Finance, insurance and real estate:
Marsh McLennan (18.93x, 14.77%), UnitedHealth (19.41x, 10.72%),
Intercontinental Exchange (24.48x, 7.84%) and American Tower (28.01x,
10.62%). With four values the median is the average of the middle two:
EV/EBIT (19.41 + 24.48) / 2 = 21.95x and ROIC (10.62% + 10.72%) / 2 =
10.67%, where the division's two dashed lines cross. Coca-Cola, in
Manufacturing, sits at 31.45x and 16.8%, a little left of and below that
division's medians of 33.24x and 17.5% (17 companies): priced slightly
below the middle of its division, with a slightly lower return.
`tests/test_scatter.py` checks these numbers,
that every point equals the screener's row for the same filters, and that
removing Apple's operating income tag takes Apple off the chart and adds one
to the not-plotted count.

### Testing the screen: did cheap companies do better?

The table shows which companies look cheap today. "Test this screen", under
the table, asks whether sorting on that multiple has separated later returns.
It covers P/E, EV/EBIT and EV/revenue since 2017.

**Read this first.** The 100 companies were chosen in 2026 because they are
large in 2026. A company that failed, shrank or was bought since 2017 is not
among them, and one that grew a hundredfold is. This is **survivorship and
selection bias**, and it lifts every group: 100 in all ranked companies became
603.7 in under ten years, which nobody choosing in 2017 could have counted on.
It may also not lift the groups equally: an expensive company of 2017 that
disappointed has probably dropped off the list, while one that delivered is
on it. So only the difference between the groups says anything, and weakly.

**How it works, step by step.**

1. **Rank.** On the last trading day of a month each company gets the multiple
   known that day (section 4, valuation history): that day's close, and only
   figures and share counts already filed. The list runs from the lowest
   multiple to the highest.
2. **Leave out, and say why.** A company with a loss, a missing line or no
   listing yet has no multiple. It goes in no third and is counted under its
   reason. With fewer than 30 ranked companies the rebalance is not drawn: 18
   and 19 companies had a P/E at the end of December 2016 and January 2017, so
   the P/E test starts with February 2017.
3. **Split into thirds.** Cheapest, middle, most expensive. If the count does
   not divide by three, the cheaper thirds take the extra companies.
4. **Buy the next day.** The ranking uses the day's closing price, so nobody
   could trade at it. Each third is bought in equal amounts at the close of
   the first trading day after.
5. **Hold.** Nothing is touched until the next rebalance: every month, every
   quarter (end of March, June, September, December) or every year (end of
   March, because most fiscal years end in December and those 10-Ks are due by
   early March). Dividends are reinvested (section 5).
6. **Rebalance and pay.** Companies that left the third are sold, new ones
   bought and the rest brought back to equal amounts. The cost, 10 basis
   points (0.10%) a side unless changed, is paid on everything bought plus
   everything sold. **Turnover** is half of that sum: the share of the group
   replaced.

**One month worked.** P/E known on Wednesday 30 April 2025, monthly rebalance,
10 basis points. 95 companies have a P/E: 32, 32 and 31 a third. Five are left
out: Intel, Cloudflare and Snowflake (losses), Booking (net income not filed for
the period) and CrowdStrike (no share count filed). Coca-Cola's P/E is 29.35,
from its 10-K; the 10-Q filed one day later is not used. That is rank 54, the
middle third. Bought at $71.29 on 1 May and valued at $72.00 on 2 June, with
no dividend between, it returned 72.00 / 71.29 - 1 = 1.0%.

| Third | Value on 1 May | Bought plus sold | Cost | Average return of its companies | Value on 2 June |
|---|---|---|---|---|---|
| Cheapest | 336.40 | 16.91% | 0.06 | +7.03% | 359.99 |
| Most expensive | 515.56 | 19.58% | 0.10 | +8.34% | 558.45 |

The cheapest third's line: 336.40 x 16.91% x 0.10% = 0.06 of cost, and
(336.40 - 0.06) x 1.0703 = 359.99. After costs it made 7.01% and the most
expensive third 8.32%, a gap of -1.31 points for the month.

**Is the gap more than chance?** The months' gaps jump about, so their average
is never exactly zero even if the multiple says nothing. The **t-statistic**
divides the average gap by its standard error, the standard deviation divided
by the square root of the number of months. Closer to zero than 2, the gap
cannot be told apart from zero. On P/E, monthly, 100 became 513.5 in the
cheapest third and 729.7 in the most expensive. That looks large, but the
average gap is -0.30 points a month with a t-statistic of -0.82 over 117
months: it cannot be told apart from zero. At twice the cost it is -0.81. The
three multiples and three frequencies give nine tests, with t-statistics
from -1.03 to 1.33: none reaches 2. With nine tries one would sometimes pass by luck, so
the section calls none of them the best.

**What to keep in mind.**

- Drawdown is measured on one mark a month; a fall within a month can be deeper.
- Until a company's first four quarters are filed (from late 2021) the multiple
  rests on its latest 10-K, up to a year old.
- EV/EBIT ranks 40 to 59 companies, because banks and others file no operating
  income, so a third can be as few as 13 companies.
- A holding still running at the last stored close is left out. Its result is
  not known, and its members would be a list of what the screen holds now.

`tests/test_screen_backtest.py` works one rebalance of six companies by hand to
the cent (ranks, weights, a dividend, turnover, cost, the next value) and
replaces every price and filing after June 2022 at random to show that the
earlier rankings do not move. The evaluation suite (section 14) plays the whole test
again from the raw files.

## 8. The DCF valuation

A discounted cash flow (DCF) valuation asks: if the business keeps producing
cash the way we assume, what is all of that future cash worth today? Money
later is worth less than money now, because money now could sit in a
Treasury bond and earn interest. So each future year's cash is shrunk
("discounted") by the return an investor could demand instead.

The DCF card sits at the bottom of the Company view. On the left are eleven
sliders, one per assumption; hover a name for its meaning, and the grey line
under each slider says how the company's default was worked out. Every move of
a slider recomputes the whole card at once.

**Step 1: project five years of free cash flow.** Starting from the latest
fiscal year's revenue:

| Line | How it is computed |
|---|---|
| Revenue | last year's revenue x (1 + revenue growth) |
| After-tax operating profit (NOPAT) | revenue x operating margin x (1 - tax rate) |
| Capex beyond depreciation | NOPAT x reinvestment rate |
| Increase in working capital | working capital share x (revenue - last year's revenue) |
| Stock pay line | none where the operating margin already holds the stock pay expense (switch on, the default); see below |
| Free cash flow (FCF) | NOPAT - capex beyond depreciation - increase in working capital - stock pay line |

"Free" cash flow is what is left for the people who financed the company,
lenders and shareholders, after the business has paid its costs and taxes and
put money back into itself to grow.

A business puts money back in two ways. One is equipment and buildings:
capital spending beyond what depreciation already charges. The other is
**working capital**: a shop that sells more must hold more stock and wait
for more customers to pay, while its suppliers wait longer to be paid by it.
Non-cash working capital is

    (current assets - cash) - (current liabilities - short-term debt)

Cash and borrowing are left out because they are how the business is
financed, which step 5 counts. The card assumes working capital stays the
same share of revenue as over the last three years, so each extra dollar of
sales ties up that share of a dollar. The share can be negative: Apple's
suppliers and customers finance more than its stock and receivables tie up
(-6.70% of revenue over FY2024-FY2026), so for Apple growth releases cash
instead.

**Stock-based compensation: pay in shares is still pay, and it is counted
once.** Many companies pay part of their staff's wages in shares and
options. Because no cash leaves the company, the cash flow statement adds
this stock-based compensation back to profit, so free cash flow as usually
reported (operating cash flow - capital spending) leaves it out. But it is
not free: each new share given to an employee is a slice of the company
that today's shareholders no longer own. Valuing the cash flow before stock
pay and then dividing by today's shares would treat the staff as working
for nothing. So the card counts stock pay as a cost like any other wage
(the switch "Count stock-based compensation as a cost", on by default).

The question is where the cost already sits. The operating margin is
operating income / revenue from the income statement, and under US
accounting rules (GAAP) operating income is already after the stock pay
expense: Coca-Cola's 10-K, for example, says its stock-based compensation
expense "was recorded in the line item selling, general and administrative
expenses" (docs/WORKED_EXAMPLE.md, step 4). So the cost is already inside
NOPAT, and subtracting it again would charge the same wage twice. A plain
example: a shop sells 1,000, pays its staff 150 in cash and 50 in shares,
and has no other costs. Its operating income is 1,000 - 150 - 50 = 800,
already after the 50. Subtracting the 50 again would value it as if it
earned 750.

The card therefore follows one rule, counting the cost once:

| Reinvestment rate comes from | Switch on (the default) | Switch off |
|---|---|---|
| capex - depreciation (depreciation tagged) | no stock pay line: the margin holds it | stock pay added back: + share x revenue |
| 1 - reported free cash flow / NOPAT (depreciation not tagged) | stock pay subtracted: - share x revenue | no line: reported free cash flow already adds it back |

The second row is the exception. When depreciation is not tagged the
reinvestment rate is worked out from reported free cash flow, which the
cash flow statement has already lifted by adding stock pay back; so there
the switch on takes it out once, and the switch off leaves it in. Of the
55 companies with a complete default DCF, 43 are in the first row and 12
in the second (Alphabet, Microsoft, Broadcom, Tesla, AMD, AbbVie, Intel,
Texas Instruments, Thermo Fisher, Union Pacific, Marriott and Quanta
Services).

    stock pay share = stock-based compensation / revenue, last three fiscal years

The default share is the company's own stock-based compensation (the
`ShareBasedCompensation` add-back on the cash flow statement, or, if that
is not tagged, the expense in the stock compensation note,
`AllocatedShareBasedCompensationExpense`) over its revenue for the last
three fiscal years. It is small for Coca-Cola (0.58%: $819m over
$140,756m, docs/WORKED_EXAMPLE.md step 4) and large for software companies
(Microsoft 4.09%, Salesforce 8.29%, Snowflake 38.20%). Microsoft's FY2026
figure, $12,405m, is the "Stock-based compensation expense" line of the cash
flow statement in its 10-K and the `ShareBasedCompensation` value under the
same accession in the SEC file; a test checks both. The share is needed
only where it changes the value: with the switch off in the first row, or
on in the second. When the filings tag neither line (Philip Morris,
Southern, Chevron, Verizon among the industrials) the slider starts empty
and says "not available"; Philip Morris and Southern still get a default
DCF with the switch on, as their margins already hold the expense, and wait
for a share only if you turn it off.

**A double count, now removed.** Until issue 113 the switch on subtracted
the share for every company, including the first row, so for 37 of the
then 48 companies with a full default DCF stock pay was charged twice: once
inside the margin and once as a line. The three statements behind the DCF
(below) exposed it, because they show the operating income the margin
comes from. For Coca-Cola the double count took $2.07 a share off ($56.28
instead of $58.35).

Counting the cost once is enough: the card divides by today's cover-page
share count, not by a count that includes shares still to be issued, which
would count the same pay twice. Next to the value per share the card gives
the diluted weighted average share count from the latest 10-K, the shares
the earnings per share were divided by, including options and unvested
stock already granted, and the value per share on that count, so you can
see the gap. For Coca-Cola the two counts are 0.3% apart; for Salesforce the
10-K's diluted count is 20.1% above a cover page dated after a year of
buybacks. A diluted count more than twice or less than half the cover page
is a tagging error, not a dilution (McDonald's 10-K tags 716.4 diluted
shares, its figure in millions), and the note says so instead of showing a
value on it.

Across the 48 companies with a complete default DCF and a tagged share,
turning the switch on (the default) instead of off moves the value by more
than 5% for 35 and by a median of -9.0%; Synopsys, whose stock pay is 11.0%
of revenue, goes from $309.83 with it added back to $142.08 with it counted.
Removing the double count changed 37 default values, 26 of them by more
than 5%, by a median of +9.8% (Amazon from $2.80 to $37.25, Synopsys from
-$25.67 to $142.08).

**Step 2: the discount rate, a weighted average cost of capital (WACC).**
Free cash flow is paid to two groups who want different returns, so the
discount rate is the average of what each wants, weighted by how much
money each has put in:

    WACC = equity weight x cost of equity + debt weight x cost of debt x (1 - tax rate)

Think of a house bought with 80% savings and a 20% mortgage. If your savings
could earn 8% elsewhere and the mortgage costs 5%, the money in the house
costs you 0.8 x 8% + 0.2 x 5% = 7.4% a year; the house has to earn that to
be worth it. A company is the same, with three twists:

- **Cost of equity** = 10-year Treasury yield + beta x equity risk premium.
  The Treasury yield (from the Treasury's daily yield curve file) is what a
  safe investment pays. The equity risk premium is the extra return
  investors want for holding the whole stock market; it cannot be read from
  any filing, so the default is a round 5% and you can move it. **Beta**
  scales that premium to the company: it is how much the share price has
  moved with the market. The app takes the last close of each month,
  computes 60 monthly returns of the stock and of SPY (a fund that holds the
  S&P 500), and divides their covariance by the variance of SPY's returns:
  the slope of the line through the points, what a spreadsheet's SLOPE gives.
  Apple's beta is 1.06 (it moves with the market), Coca-Cola's 0.24 (it
  barely does), so investors ask Coca-Cola's shareholders for less. 99 of
  the 100 companies have the 60 monthly returns (median beta 1.00, from 0.14
  to 3.64); Constellation Energy, which started trading in January 2022, has
  59, so its default is 1, average market risk, and the line under the
  slider says so (the beta panel below shows that reason instead of a
  chart). A beta above the slider's 2.5 (AMD 2.61, Carvana 3.64) is
  kept at 2.5.
- **Cost of debt** = interest expense / average total debt over the last two
  balance sheets: the interest rate the company actually paid. When a
  company does not tag its interest expense (Apple, since FY2026), the
  default is the Treasury yield + 1.5 points, a stated round spread, not a
  figure from the filings. Interest is paid before tax, so each dollar of it
  saves tax: the WACC uses the cost of debt x (1 - tax rate).
- **Weights**: debt / (debt + equity), with debt from the latest balance
  sheet and equity at its market value, the close times the shares
  outstanding, because that is what the shareholders' stake is worth today.
  Without a stored price the app uses book equity and says so. Book equity
  can be far below market value (buybacks reduce it), and when it is
  negative there is no default debt weight at all: the slider starts empty.

**How sure is the beta? The beta panel.** A beta is not a fact read from a
filing. It is an estimate from 60 points, and 60 scattered points do not pin
a line down exactly. Draw the line again through a different five years, or
leave out one wild month, and the slope changes. The DCF card has a beta
panel under the result that shows how much:

- **The chart.** Each dot is one month: SPY's return across, the stock's
  return up. Hover a dot for its month and both returns; 'Show data' lists
  all 60. The line is the least-squares line, the one that makes the squared
  vertical distances from the dots to it as small as possible; its slope is
  the beta. The shaded band is where the line itself could lie at 95%
  confidence. It is narrowest in the middle of the cloud and widens at the
  ends, because a line pivots around its centre.
- **The standard error of beta** is the typical amount the slope would move
  if the 60 months had come out differently. It is large when the dots sit
  far from the line (the stock moves for its own reasons as well as the
  market's) and small when SPY's returns are spread wide (a long lever pins
  the slope down). The formula: s / square root of the sum of (SPY return -
  its mean)^2, where s is the typical distance of a dot from the line,
  square root of (sum of squared distances / (60 - 2)). It is 60 - 2 because
  two numbers, the slope and the intercept, were already fitted from the
  same points.
- **The 95% interval** is beta +- t x the standard error, where t is 2.002,
  the value from Student's t distribution for 58 degrees of freedom (with
  many more months it would be the familiar 1.96). The idea: if the stock's
  true beta were outside this range, data like these would be unusual.
- **The intercept** (often called alpha) is the line's height where SPY's
  return is zero: the stock's average monthly return in a flat market.
  **R-squared** is the share of the stock's monthly ups and downs that SPY's
  moves explain: 1 if every dot sat on the line, 0 if the line explained
  nothing.

Coca-Cola is the clearest case. Its beta is 0.24 with a standard error of
0.128, so the interval runs from -0.02 to 0.49, and its R-squared is only
0.057: SPY explains about 6% of how Coca-Cola's price moves month to month.
At the default sliders the DCF gives $92.34 a share at the low end, $58.35
at 0.24 and $41.56 at the high end. The same 60 months support any of those
three values. Apple's beta is 1.06 with a standard error of 0.150 (0.76 to
1.36): $180.04, $144.73 and $120.76. Across the 99 companies with 60 months
the median standard error is 0.20 (51 are at 0.20 or more, from 0.128 for
Coca-Cola to 0.899 for Carvana) and the interval contains 1, average market
risk, for 63 of them. Of the 50 of them with a full default DCF (banks and
insurers get the residual income card instead), the 47 with a positive value have a median gap of 80% of that value between the
two ends of the interval. No slider on the card moves the value that much
by a typical step, which is why the panel puts the three values next to
the chart. Each of the three is a full DCF with only beta changed, the same
number you get by moving the beta slider there.

**The Blume adjustment.** Studies of many stocks (Marshall Blume, 1971)
found that betas measured over one period drift toward 1 in the next: a
very high beta is partly luck and tends to come down, a very low one tends
to go up. The adjusted beta is 0.67 x the regression beta + 0.33 x 1, a
weighted average that pulls the estimate a third of the way toward the
market's 1. Some data providers show it instead of the raw beta. It is a
switch under the sliders, off by default; on, the beta slider starts at
the adjusted value (Coca-Cola 0.67 x 0.24 + 0.33 = 0.49, $41.74 a share)
and the panel's three rows are adjusted the same way. It does not make the
estimate more certain. It moves it toward 1, and that only helps if the
stock is like the average stock in those studies. A company with no
regression keeps a beta of 1, which the adjustment leaves at 1.

**Price returns or total returns.** The regression uses price returns: each
month's change in the close. A second switch, "Beta on total returns", runs
the same regression on the months' total returns instead (section 5: the
dividends reinvested), for both the stock and SPY, and moves only the beta
slider; it is off by default, so the DCF never moves without the reader
asking. The two differ little, because a dividend adds about the same small
amount in the months it is paid whatever the market does: over the 99
companies with 60 returns the median beta moves by +0.007, from -0.05 for CME
to +0.05 for Carvana. Coca-Cola's goes from 0.24 to 0.23, Verizon's from 0.23
to 0.24.

In the workbook the Beta sheet holds the month-end closes behind each
return, with the returns as formulas and the regression as Excel's own
SLOPE, INTERCEPT, RSQ and STEYX. The standard error is STEYX / SQRT(DEVSQ)
and the interval uses T.INV.2T. The Inputs sheet's beta is a formula
pointing at SLOPE (or at the Blume cell when the switch is on), so a reader
can edit a close and watch the value change. A test recalculates the sheet
and matches every statistic to numpy's least squares and to the app within
1e-9.

**Which day's yield.** The Treasury publishes one yield curve per business
day, and the app uses the latest 10-year yield it has stored. The DCF card,
and the residual income card for banks and insurers, say which day that is:
"10-year Treasury par yield 5.02% of 2026-12-21, 2 business days before the
latest stored close of 2026-12-23". A discount rate whose date is hidden is a
number without a source. If the yield is more than 10 business days (two
trading weeks) older than the latest stored stock or ETF close, the card
turns the line into a warning that says the rate is stale and how many days
behind it is. That happens when a year's Treasury file is missing: the
closes keep moving and the yield does not.

A business day here is a day the bond market opens, because that is when
the Treasury publishes a curve: Monday to Friday less the holidays SIFMA
(the bond dealers' association) recommends as full closes. The list in
`bond_calendar.py` is made from the stated rules, from 2017 to the year of
the run date:

| Holiday | Rule |
|---|---|
| New Year's Day | 1 January; Sunday moves to Monday; Saturday is not moved |
| Martin Luther King Jr. Day | third Monday of January |
| Presidents' Day | third Monday of February |
| Good Friday | two days before Easter Sunday |
| Memorial Day | last Monday of May |
| Juneteenth | 19 June, from 2022; Saturday moves to Friday, Sunday to Monday |
| Independence Day | 4 July; Saturday to Friday, Sunday to Monday |
| Labor Day | first Monday of September |
| Columbus Day | second Monday of October |
| Veterans Day | 11 November; Sunday to Monday; Saturday is not moved |
| Thanksgiving | fourth Thursday of November |
| Christmas Day | 25 December; Saturday to Friday, Sunday to Monday |

plus SIFMA's exceptions: Good Friday 2021, 2023 and 2026 fell on the day of
the monthly jobs report and were early closes (the market opened, so they
count), and 5 December 2018, President George H. W. Bush's day of mourning,
was a full close. A test checks the list against every date in the stored
Treasury curves: from 3 January 2017 to 21 December 2026 there is a curve on
every business day (2,492) and on no other day.

Counted by hand on the November and December 2026 calendar, a yield of
Friday 20 November against a close of Monday 7 December is 10 business days
old (23, 24, 25, then 27 because Thanksgiving on the 26th is skipped, then 30
November to 4 December, then 7) and still fine; against Tuesday 8 December
it is 11 and stale. A yield of Monday 21 December is 10 days old on
Wednesday 6 January 2027 (Christmas and New Year's Day both skipped) and
stale on Thursday 7 January. Counting Monday to Friday alone would call the
rate a day staler after each holiday.

The Treasury files run from 2017 (the backtest in section 9 needs the yield
on every filing date since then) to the year of the run date, so the first
run of January 2027 fetches the 2027 curve. If that file is not there yet
(it has no rows on the first days of a year, or the run was offline), the
run does not stop: it lists the missing year, and the cards fall back to the
last 2026 yield with its date, turning stale after two weeks.

**The yield curve and the term spread.** The 10-year yield is one point of
a curve. Each business day the Treasury publishes what the government pays
to borrow for 14 lengths of time, from 1 month to 30 years, and the stored
files hold every one of those curves since 2017. The Rates section of the
DCF card, right under the WACC lines, draws the whole curve on three days:
the day of the yield the DCF uses, one year earlier (three or five with a
switch) and the day the company filed its latest 10-K. The maturity axis is
on a log scale, so the six maturities under one year are not squeezed into
the left edge. A day the bond market was closed takes the curve of the
business day before: one year before Monday 21 December 2026 is a Sunday,
so the earlier curve is Friday 19 December 2025. For Apple:

| Curve | 3-month | 2-year | 10-year | 30-year | 10-year minus 2-year |
|---|---|---|---|---|---|
| 2026-12-21, the DCF's | 4.45% | 4.86% | 5.02% | 5.41% | +0.16 points |
| 2025-12-19, a year earlier | 3.62% | 3.48% | 4.16% | 4.82% | +0.68 points |
| 2026-11-03, Apple's 10-K filed | 4.21% | 4.61% | 4.95% | 5.32% | +0.34 points |

Normally the curve slopes up: lending for longer is paid more, because the
lender's money is tied up longer and a rise in rates would hurt more. The
**term spread** is the 10-year yield minus the 2-year. When it is below zero
the curve is **inverted**: the market expects short rates to fall, which in
the past has often come before a recession. The second chart plots the
10-year, the 2-year and the spread at every month end, and shades the days
the curve was inverted. Counted from the stored files there are 544 such
business days in five stretches; nearly all of them are one stretch, 6 July
2022 to 26 August 2024 (537 days), deepest on 3 July 2023, when the 2-year
paid 4.94% and the 10-year 3.86%, a spread of -1.08 points. The test file
checks 28 August 2019 (1.50% and 1.47%), 1 April 2022 (2.44% and 2.39%) and
3 July 2023 against the files' own rows.

A month end is the last day of the month the bond market was open, from
`bond_calendar.py`, not the last weekday: Monday 31 May 2021 was Memorial
Day, so May 2021 ends on Friday 28 May (10-year 1.58%, 2-year 0.14%). The
query (`queries.month_end_yields`, in SQL) numbers the business days and the
stored curves of each month backwards with ROW_NUMBER and keeps the first
of each. December 2026 is still running, so its point is the latest curve,
21 December, and is labelled as month to date.

Under the yields, a second panel answers "how much of the change in value is
the rate?". At each month end the DCF is run again with only the 10-year
yield changed to that month's, every other assumption at the sliders.
Apple's value per share is $342.45 at the lowest month end, 0.55% on 31
July 2020 (cost of equity 0.55% + 1.06 x 5% = 5.85%, WACC 5.84%), and
$144.73 at today's 5.02% (WACC 10.24%): the same forecasts of the same
company are worth $197.71 less a share because money costs more. Each of
three month ends is checked in a test against a whole DCF run with that
day's yield. Where the WACC falls to terminal growth or below, the DCF has
no answer and the line has a gap: Coca-Cola's low beta (0.24) gives a WACC
under 2.5% at 13 month ends of 2020 and 2021, and at 1.30% (31 August 2021)
its WACC of 2.54% is 0.04 points above growth, so the terminal value, which
is divided by that gap, makes the value $5,085.18. A value that explodes as
the rate falls says the rest of the assumptions are out of range at that
rate, not that the company was worth that much.

For Apple: cost of equity 5.02% + 1.06 x 5% = 10.32%; cost of debt 6.52% x
(1 - 16.99%) = 5.41%; debt weight $80,111m / ($80,111m + $4,970,152m) =
1.59%; WACC = 98.41% x 10.32% + 1.59% x 5.41% = 10.24%. Apple has so little
debt next to its market value that its WACC is almost its cost of equity.
Coca-Cola's is 5.88% (docs/WORKED_EXAMPLE.md step 5).

Before the WACC the app discounted every company at Treasury + 5% (10.02%
here), the cost of equity of a company of average risk with no debt. That
missed both what makes one company riskier than another and the cheaper,
tax-deductible debt.

**Step 3: present values.** Each year's FCF is divided by (1 + WACC) to the
power of the year: year 1 once, year 5 five times. Cash is assumed to arrive
at the end of each year.

A real business collects its cash all through the year, not on 31 December.
The "Mid-year discounting" switch under the sliders models that: each year's
cash is assumed to arrive in the middle of the year, so year 1 is discounted
half a year, (1 + WACC)^0.5, year 2 one and a half years, and so on. The
terminal value moves half a year earlier too. Every present value, and so
the enterprise value, is then exactly (1 + WACC)^0.5 times the end-of-year
one: at Coca-Cola's 5.88% WACC that is 1.0290, 2.9% more. The switch is off
by default; across the 55 companies with a complete default DCF it raises
the median value by 5.1%. The card names which timing it used.

**Step 4: the terminal value.** The company does not stop after five years.
From year 6 on, revenue and free cash flow are assumed to grow at the
terminal growth rate forever. The value of a cash flow growing for ever at a
steady rate is

    terminal value = FCF in year 6 / (WACC - terminal growth)

where FCF in year 6 = (NOPAT in year 5 x (1 - reinvestment rate) - stock pay
line's share x revenue in year 5) x (1 + terminal growth) - working
capital share x revenue in year 5 x terminal growth: working capital and
any stock pay line grow with revenue at the terminal rate too. This is
only defined when the WACC is above the terminal growth rate; otherwise the
card says it is not computed. The terminal value is worth something at the
end of year 5, so it is discounted five years like the year-5 cash flow.
It usually makes up most of the value, and the card shows that share.

**Step 5: from the business to one share (the bridge).**

    enterprise value = present value of years 1-5 + present value of the terminal value
    equity value     = enterprise value
                       - debt (long-term + short-term)
                       - preferred stock
                       - noncontrolling interests (and redeemable ones)
                       + cash and equivalents
                       + short-term investments
    value per share  = equity value / shares outstanding

The free cash flow belongs to everyone who funds the business. A common
shareholder is paid last, so every other claim comes off first: the lenders
(debt), the preferred shareholders, and the outside owners of subsidiaries
the company consolidates (noncontrolling or minority interests: Coca-Cola
consolidates bottlers it only partly owns, so its free cash flow includes
cash that belongs to the other owners, $2,106m on its 2025 balance sheet).
Cash and short-term investments (deposits and securities the company can
sell within a year) are added back because the business does not need them
to produce the cash flows.

Each line is read from the latest balance sheet by its own tag, and the
DCF card lists every line with its tag and the accession number of the 10-K
it came from. Debt and cash must be there or the DCF does not run. The
others count only where the 10-K tags them: most companies have no preferred
stock and tag none, so an untagged line reads "not available" and nothing is
taken off for it, which the card says next to the line.

Leases. Since 2019 US companies put their operating leases (stores,
offices, aircraft) on the balance sheet as a liability: the present value of
the rent still to pay (Walmart's was $15,572m at January 2026). It looks
like debt, but the rent is already an operating expense, so operating income
and the free cash flow are after it. Taking the liability off as well would
charge the rent twice. So the DCF lists the lease liability on the card,
marked "not deducted", and leaves it out of the sum. The one place leases
are counted is EV/EBITDA in the football field (section 9), and only for a
company that tags both the liability and the year's lease cost: then the
liability is added to its enterprise value and the lease cost to its EBITDA,
so both sides of the multiple are before rent. A company that tags only one
of the two keeps the plain EV/EBITDA.

Finance leases are a gap: Walmart prints $6,761m of finance lease
obligations (856 due within a year, 5,905 later) that are not in its debt
tags, so they are not deducted; Coca-Cola's long-term debt tag
(`LongTermDebtAndCapitalLeaseObligations`) already includes its finance
leases. Adding a finance lease line would double count for every company
whose debt tag includes them, so it is left out and stated here instead.

The share count is from the cover page of the latest 10-K or 10-Q, as in
the valuation snapshot. Against the old bridge, debt minus cash only, the
default DCF moves by more than 5% for 9 of the 55 companies with a complete
default (AMD, Alphabet, Amazon, Cisco, S&P Global, Tesla and Texas
Instruments through their short-term investments; American Tower and Williams the other
way, through minority interests).

**Where the defaults come from.**

| Assumption | Default |
|---|---|
| Revenue growth | Average yearly revenue growth over the last three fiscal years; last year's growth if three are not available |
| Operating margin | Total operating income / total revenue over the last three fiscal years |
| Tax rate | Income tax / income before tax in the latest year; the 21% US federal rate if the company made a pre-tax loss |
| Reinvestment rate | (Capital expenditure - depreciation) / NOPAT over the last three years. If depreciation is not tagged: 1 - free cash flow / NOPAT, the share of profit that did not come out as cash |
| Working capital share | Total non-cash working capital / total revenue over the last three years; 0% when the reinvestment rate uses 1 - free cash flow / NOPAT, which already holds working capital |
| Beta | Slope of 60 monthly returns of the stock on SPY from the stored closes; 1 when they are not stored |
| Equity risk premium | 5% (a common round assumption, not from the filings) |
| Cost of debt | Interest expense / average total debt of the last two balance sheets; Treasury + 1.5 points when interest expense is not tagged |
| Debt weight | Debt / (debt + close x shares); debt / (debt + book equity) when no price is stored |
| Terminal growth | 2.5%, about the long-run nominal growth of the economy |
| Stock-based compensation share | Total stock-based compensation / total revenue over the last three years; not available when untagged |

Three years are used for margin, reinvestment and working capital so that
one unusual year does not set the whole valuation. A default outside a
slider's range is set to the nearest end, and the line under the slider says
so. If the filings lack a line a default needs, there is no default: Johnson
& Johnson reports no operating income, so its operating margin slider starts
empty and the card asks you to set one, and banks report no current assets,
so their working capital slider starts empty. Nothing is guessed for you.
The same holds for the starting figures: if the latest balance sheet has no
debt or cash line, or there is no cover-page share count, the DCF is "not
available" and the card says which figure is missing.

**Worked example, Apple** (FY2026 base year, USD millions, defaults):

- Revenue growth 7.7% a year: FY2023 revenue $383,285m grew to $478,834m in
  FY2026, and (478,834 / 383,285)^(1/3) - 1 = 7.7%.
- Operating margin 32.2% = $414,329m / $1,286,030m over FY2024-FY2026.
- Tax rate 17.0% = $27,062m / $159,237m in FY2026.
- Reinvestment 0%: over the three years Apple's depreciation was $5,363m
  more than its capital spending, a rate of -1.6%, which the slider shows as
  its minimum, 0%.
- Working capital share -6.70% = -$86,208m / $1,286,030m over FY2024-FY2026.
- Stock-based compensation 2.98% = $38,340m / $1,286,030m over FY2024-FY2026,
  already inside the operating margin (Apple tags depreciation), so with the
  switch on there is no stock pay line.
- WACC 10.24% (step 2); terminal growth 2.5%.

| | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
|---|---|---|---|---|---|
| Revenue | 515,711 | 555,427 | 598,202 | 644,272 | 693,889 |
| NOPAT | 137,913 | 148,534 | 159,973 | 172,293 | 185,562 |
| Increase in working capital | -2,472 | -2,662 | -2,867 | -3,088 | -3,326 |
| Free cash flow | 140,385 | 151,197 | 162,841 | 175,382 | 188,888 |
| Discount factor | 0.9071 | 0.8229 | 0.7464 | 0.6771 | 0.6142 |
| Present value | 127,345 | 124,413 | 121,548 | 118,750 | 116,015 |

Growth releases working capital, so free cash flow is a little above NOPAT.
Present value of years 1-5: $608,072m. Year 6 cash flow: 185,562 x 1.025 +
6.70% x 693,889 x 2.5% = $191,364m; terminal value 191,364 / (10.24% - 2.5%)
= $2,472,508m, worth $1,518,616m today (71% of the total). Enterprise value
$2,126,688m, minus debt $80,111m plus cash $36,305m and current marketable
securities $20,417m gives equity of $2,103,299m, or **$144.73** for each of
the 14,532m shares ($160.90 with the stock pay switch off, which adds the
2.98% back; $128.57 under the old double count. Apple tags no preferred
stock or minority interest, and its $12,912m of operating lease liabilities
are listed but not deducted). Apple closed at
$342.01 that day.

How to read the gap: the market price implies much more optimistic
assumptions than these defaults. With the equity risk premium at 3% instead
of 5% (a WACC of 8.15%) the value rises to $200.05, and at 2% (7.11%) to
$246.52. Apple's 7.7% growth with no reinvestment is itself generous: growth
usually has to be paid for. Where the reinvestment rate is above zero the
card shows the "implied return on new investment" (growth / reinvestment
rate); if that number is far above what the company earns on its capital
today (its ROIC), the assumptions do not fit together.

Across the 100 companies, the filings and prices give every default for 50
(Philip Morris and Southern among them, which tag no stock-based
compensation but need no share, as their margins already hold it; 42 when
prices were stored for five companies only, because without a close the
debt weight falls back on book equity, which is negative for nine). For the others the most common gaps are no reinvestment rate (33: no
operating income or tax line), no working capital share and no operating
margin (25 each: banks, insurers and some drug and industrial companies),
no debt weight (24: no debt line), no
short-term debt line (18), no cost of debt (17), no long-term debt line
(14) and no stock-based compensation (8, each also missing another
default). Every company now has a cover-page share count: the 15 that file
one per share class get their classes added up (section 4). Of the 55 with
a full default DCF, 46 come out below the latest close, by a median of
64.4% (Alphabet $87.58 vs $289.42, Apple $144.73 vs $342.01,
Microsoft $213.85 vs $458.76, Coca-Cola $58.35 vs $92.78, Walmart $31.30 vs
$121.66, Nvidia $67.38 vs $140.81). The defaults are a mechanical starting
point, not a fair value.

**Banks and insurers: the residual income model.** For a bank, borrowing
and lending is the business itself. Deposits are its raw material, not the
way it is financed, so "debt" in a WACC means nothing, a bank has no working
capital in the usual sense, and its capital spending says little about how
much it reinvests. A free cash flow DCF cannot be built from such a balance
sheet. So for every company in SIC groups 60 to 67 (banks, credit companies,
brokers, insurers, real estate trusts and other finance filers, 24 of the
100) the Company view shows a residual income card instead of the DCF card.

The idea fits in one sentence: a bank is worth its book equity plus the
present value of whatever it earns above what its shareholders ask for on
that equity. Book equity is the shareholders' money in the business
(assets minus liabilities). If shareholders ask for 10% a year and the bank
earns 14% on its equity (its return on equity, ROE), the extra 4 points on
each dollar of book equity is the **residual income**: profit after a charge
for the shareholders' capital. A bank that earns exactly 10% adds nothing
beyond its book value, so it is worth 1x book; one that earns less is worth
less than its book value, however much it grows.

Year by year, for five years after the latest fiscal year:

- net income = ROE x the book equity at the start of the year;
- dividends = payout ratio x net income; what is not paid out is added to
  book equity, so book equity grows at ROE x (1 - payout ratio);
- residual income = (ROE - cost of equity) x the book equity at the start of
  the year, discounted at the cost of equity.

After year five the gap between ROE and the cost of equity is assumed to
close by a stated share each year (the **fade**): competition and regulators
wear down above-normal returns. Residual income then changes each year by
(1 + book growth) x (1 - fade), and the terminal value adds up that
shrinking stream. The value is book equity + the present value of the five
years + the present value of the terminal value, divided by the cover-page
share count. Dividing that value by book equity per share gives the
**implied price-to-book**, shown next to the price-to-book at the latest
close, the measure bank analysts quote most.

Each assumption has a slider, an explanation on hover and a default from
the filings:

| Assumption | Default |
|---|---|
| ROE | the median of the company's yearly ROE (net income / average equity) over every stored year, so one unusual year does not set it |
| Payout ratio | dividends paid / net income over the last three fiscal years; the note under the slider adds what buybacks returned |
| Cost of equity | 10-year Treasury yield + beta x 5% equity risk premium, beta from 60 monthly returns on SPY as for the DCF |
| Fade | 20% a year, a round assumption not from the filings (the gap halves in about three years) |

A grid under the result shows the value per share for the cost of equity 1
and 0.5 points either side (rows) and ROE 2 and 1 points either side
(columns); its bold centre cell is the base case. When a figure the model
needs is missing, the card says which and why instead of a value: no
shareholders' equity line, equity at or below zero (there is no capital to
earn a return on), no cover-page share count, or no dividends tagged (then
the payout slider must be set). Nothing is filled in.

**Checking it.** A toy bank with $1,000 of book equity, a constant 12% ROE,
half its profit paid out (so book equity grows 6% a year), a 10% cost of
equity and no fade has residual income of 20 in year one growing 6% a year
for ever, worth 20 / (10% - 6%) = 500, so the bank is worth 1,500. That is
the textbook formula book x (ROE - growth) / (cost of equity - growth) =
1,000 x 6% / 4%, and the code gives it exactly; a second toy with a 50%
fade is worked year by year in the test, and a bank whose ROE equals its
cost of equity is worth its book whatever it pays out. JPMorgan Chase's
fiscal 2025 is worked by hand from its 10-K in
[WORKED_EXAMPLE.md](WORKED_EXAMPLE.md), step 12: ROE 14.07% (the median of
nine years), payout 27.18%, cost of equity 10.23%, $179.34 a share or 1.31x
book, against a close of $308.99 (2.26x book).

On the committed data 22 of the 24 finance filers get a value from the
defaults; Berkshire Hathaway and Simon Property tag no dividends paid, so
their payout slider starts empty (CME and Interactive Brokers have a value
now that their share classes are added up). The value is below the close
for 20 of the 22. Interactive Brokers' $1,315.42 against an $82.13 close
is not a finding: its net income tag (ProfitLoss) includes the profit of
the 73.7% of IBG LLC that belongs to other owners, while its equity and
share count are the listed company's, so its ROE is far too high. Three
reasons are worth knowing before reading much into that. Buybacks: banks
return much of their profit by buying back shares, which the default payout
leaves out (JPMorgan's dividends and buybacks together were 63.7% of net
income against 27.18% for dividends alone). Preferred stock is inside
shareholders' equity and is not separated from the common shareholders'
part. And real estate trusts (SIC 6798) must pay out most of their taxable
income, so their dividends exceed their accounting net income and the
payout default is held at 100%; their book equity is property at
depreciated cost, so the model says little about them.

**The sensitivity grid.** The two inputs that move a DCF most are the
WACC and the terminal growth rate. The grid shows the value per share for
the WACC 1 and 0.5 points below and above the base case (rows) and terminal
growth 1 and 0.5 points below and above (columns). The bold centre cell is
the base case itself, so it always equals the value above. For Apple's
defaults the grid runs from $116.14 (11.24% and 1.5%) to $189.24 (9.24% and
3.5%). A cell where the WACC is not above terminal growth reads "rate <=
growth". Moving the WACC in the grid moves the discount rate as a whole;
to see where a change comes from, move beta, the premium, the cost of debt
or the debt weight with their sliders instead.

**The 3D view: what the price needs.** The grid answers "what is the share
worth if I change these two assumptions?". The 3D view under it turns the
question round: "which assumptions would make the share worth what it
costs?". It draws the value per share as a surface over two assumptions at a
time, with the other four held where the sliders are, and the latest close as
a flat grey plane at that height:

- **WACC by terminal growth.** The same calculation as the grid on a finer
  mesh: every quarter point from 2 points below to 2 points above the WACC
  the sliders give (17 rates) and from 1.5 points below to 1.5 points above
  the slider terminal growth (13 growths). The grid's 25 cells are points of
  this mesh, and a test checks that the surface has exactly the grid's value
  at each of them, for the toy company and for all 42 companies with a full
  default DCF.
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

- For a given WACC only the terminal value depends on terminal growth. The
  price fixes the firm's value (price x shares + debt - cash), the first
  five years are worth what they are worth, so the terminal value needed is
  the difference, and one line of algebra gives the growth that produces it.
  Without working capital it is g = (needed terminal value today x r -
  year-5 cash flow today) / (needed terminal value today + year-5 cash flow
  today); with it the year-6 cash flow has a part that does not grow with
  (1 + g), and the formula gains one term (backtest.py writes it out). This
  is the same formula as the backtest's market-implied growth in section 9.
- Every year's free cash flow is revenue x margin x (1 - tax) x (1 -
  reinvestment) less the working capital, which does not depend on the
  margin. So the firm's value is a straight line in the margin: its value
  at a 0% margin plus the margin times the difference between its values at
  100% and at 0%. The margin the price needs is read off that line.

Checked by hand on the toy company (10% growth, 20% margin, no working
capital, 10% discount rate, 2% terminal growth, $139.75 a share): at a price of $200 the firm must
be worth 2,000 + 300 - 100 = 2,200; years 1-5 are worth 450, so the
terminal value must be worth 1,750 today, and with the year-5 cash flow worth
90 today, g = (1,750 x 0.10 - 90) / (1,750 + 90) = 85 / 1,840 = 4.62%. At 20%
margin the firm is worth 1,597.5, so at 100% it would be worth 7,987.5, and
the margin the $200 price needs is 2,200 / 7,987.5 = 27.54%. The tests check
both numbers and that the DCF at them gives exactly $200.

**Apple on the defaults** (close $342.01 on 21 December 2026, DCF $144.73).
The WACC surface runs from $102.66 to $255.43 a share, so the whole surface
lies under the price plane: none of its 221 points reaches the price. At the
10.24% WACC the price would need terminal growth of 7.40%, far above
long-run growth of the economy. The growth and margin surface (growth -2.3%
to 17.7%, margin 22.2% to 42.2%) also stays under the plane, and at 7.7%
growth the price would need an operating margin of 76.1%, against the 32.2%
Apple earned over FY2024-FY2026. By hand: the price needs a firm worth
$342.01 x 14,532m shares + $80,111m debt - $36,305m cash - $20,417m
current marketable securities = $4,993,541m. Working capital does not depend
on the margin, and stock pay is inside it, so the firm's value is a
straight line in the margin: at a 0% margin it is $19,935m (the cash its
suppliers finance as revenue grows) and at 100% $6,559,055m, so the margin
must be (4,993,541 - 19,935) / (6,559,055 - 19,935) = 76.1%.

Move the equity risk premium to 2% (a 7.11% WACC) and the picture changes:
the surface runs from $144.59 to $986.73, 48 of its 221 points (21.7%) are
worth at least the price, and at 7.11% the price needs terminal growth of
3.92%, inside the surface's 1% to 4%, where the orange line crosses the
slider's WACC. On the growth and margin surface 71 of 441 points (16.1%)
reach the price; at 7.7% growth it needs a 44.7% margin. The two pictures are
[docs/dcf-surface-rate-growth.png](dcf-surface-rate-growth.png) and
[docs/dcf-surface-growth-margin.png](dcf-surface-growth-margin.png), taken
from the app by `python scripts/capture_valuation_3d.py`, which moves the real
slider.

For the other hand-checked companies on their defaults: at its 10.28% WACC
Microsoft's price needs 7.12% terminal growth or a 90.5% margin (it earned
45.8%; its reinvestment rate comes from reported free cash flow, so its 4.09%
stock pay is a separate line), Walmart's at 7.41% needs 6.11% or 15.3%
(4.2%), and Coca-Cola's at 5.88% needs 3.75% or 37.9% (24.9%). Coca-Cola is the one of the five whose
surface reaches its price on the defaults (52 of 221 points), because its
low beta puts its WACC 4.1 points below the old Treasury + 5%. Read this as
"the market prices in a lower discount rate, faster growth for longer, or
both, than these mechanical defaults", not as "the shares are too dear".
The DCF here leaves out much that the market sees, from share buybacks to
the value of the brand.

Steep is normal. Near the corner where the WACC comes close to terminal
growth the value shoots up, because the terminal value divides by their
difference. On Apple's defaults the lowest rate shown (8.24%) stays 4.24
points above the highest growth (4%); with a 2% premium the gap is only 1.11
points, which is where Apple's $986.73 comes from. Coca-Cola's 5.88% WACC
puts its lowest rate (3.88%) a hair below 4% growth, so that corner is empty
and its surface reaches $1,598.58 next to it. A point where the rate is not
above growth is left empty. Computing a surface takes a median 1.0 ms (rates
and growths) and 3.0 ms (growth and margin) for Apple, and about 6 ms with
the chart.

**The football field: the DCF beside what peers trade at.** A DCF is one
way to value a company; analysts also ask what similar companies cost, and
show every method as a range on one chart, called a football field because
the bars look like the yard lines. Under the sensitivity grid the card draws
one horizontal bar per method, in dollars per share:

- **DCF (sensitivity grid)**: from the lowest to the highest of the grid's
  25 values, with a tick at the base case. A long bar means the value
  depends heavily on the WACC and terminal growth.
- **Four peer multiples**: what the company would be worth if it traded
  like its five nearest peers by financial profile (section 15). For each
  peer the app computes four multiples from its close, its cover-page
  shares and its latest 10-K: **EV/Revenue**, **EV/EBIT** (operating
  income), **EV/EBITDA** and **P/E**. EBITDA is not a line companies tag,
  so it is derived as operating income + depreciation and amortization and
  labelled as derived. The lowest, median and highest peer multiple are each
  multiplied by the company's own figure. An EV multiple gives an enterprise
  value, so the same bridge as the DCF follows (section 8: minus debt,
  preferred stock and minority interests, plus cash and short-term
  investments), divided by the cover-page shares. EV/EBITDA counts the
  operating leases on both sides where the company tags its lease liability
  and lease cost: enterprise value plus the lease liability over EBITDA plus
  the lease cost, and the lease liability comes off again in the bridge;
  the hover marks such a peer "leases counted". P/E already gives a price per share (it
  is the equity holders' multiple), so it needs no bridge. A table under the
  chart shows every step of the bridge for the low, median and high.
- **Warranted (regression)**: from the lower to the higher of the values at
  the warranted EV/EBIT and the warranted P/E (section 4), on the latest
  fiscal year, through the same bridge. A company in only one of the two
  regressions gets a single point, and one in neither gets the reason. A
  second table shows each rule, its R-squared, the company's figures, the
  warranted and actual multiples, the residual and the value per share.
- **52-week traded range**: the lowest daily low and highest daily high of
  the last 52 weeks, when the company has stored prices.

Two vertical lines mark the base DCF (dashed) and the latest close (solid).
Hovering a bar names each peer and its multiple. Every peer close is taken
on or before the company's own close, so all multiples are measured on the
same day.

A multiple of a loss means nothing: a P/E of -15 does not say the company
is cheap. So a peer whose figure is missing, zero or negative is left out of
that range and named in the hover with the reason (Merck, J&J and IBM tag no
operating income, so Coca-Cola's EV/EBIT rests on Union Pacific and
Verizon). When the company's own figure is missing or negative (an
operating loss, a loss per share), the row reads "not meaningful" with the
reason and has no bar. Nothing is estimated.

For Coca-Cola on 21 December 2026 the bars run: DCF $35.09 to $148.60 (base
$58.35); EV/Revenue $20.25 to $82.42; EV/EBIT $30.25 to $56.66; EV/EBITDA
$16.42 (Verizon is the only peer with both operating income and
depreciation tagged, so it is a single point); P/E $37.57 to $76.60;
warranted $83.58 to $117.06; traded range $67.27 to $100.56,
with the close at $92.78. Every peer bar and the base DCF sit below the price: the market pays more for Coca-Cola's
earnings than for these peers'. [WORKED_EXAMPLE.md](WORKED_EXAMPLE.md),
step 9, works the EV/EBIT bar by hand. Every company has its own stored
prices, so each peer's multiple uses its own close on or before the
company's (Union Pacific's $282.65 and Verizon's $50.18 of 21 December
2026 here); a peer drops out of a bar only for a missing or negative figure
or a missing share count.

**Scenarios: what a weak, typical or strong year of its own would mean.**
The defaults use the last three years, which may be unusually good or bad.
The scenario table under the football field asks instead: if the next five
years looked like a weak, a typical or a strong year from this company's own
filed history, what would a share be worth?

- For every stored fiscal year the app works out two numbers from the
  filing: revenue growth (this year's revenue over last year's, minus 1)
  and operating margin (operating income over revenue). A year without the
  previous year, or without one of the lines, is left out, never guessed.
- **Bear** takes the 25th percentile of each: the growth and the margin that
  a quarter of the company's years fell below. **Base** takes the median
  (half above, half below) and **bull** the 75th percentile.
- A percentile is computed the way a spreadsheet's PERCENTILE.INC does:
  sort the years, go to position (number of years - 1) x 25% (counting from
  0), and if that falls between two years, take the point on the straight
  line between them. Nine growth rates put the 25th percentile at position
  2, exactly the third-lowest year.
- Every other assumption (tax, reinvestment, the WACC and so on) stays at the
  slider. The table shows each scenario's growth and margin, the value per
  share and how far that is from the latest close.
- With fewer than 5 growth rates or 5 margins the table says "not available"
  and how many years there are: a quartile of three numbers means little.
  BlackRock has four stored fiscal years, so three growth rates, and gets no
  scenarios. All 55 companies with a full default DCF have enough years
  (the benchmark counts them; README, Results).

Growth and margin are taken separately, so the bear case pairs a weak growth
year with a weak margin year even if they were different years. That makes
it a deliberately unkind case, not a forecast. Coca-Cola's history includes
2017 and 2018, when it sold its company-owned bottlers and revenue fell much
more than profit; its bear case (-5.28% growth, 22.24% margin) values a
share at $30.83, its base case at $58.69 and its bull case at $81.54
against a $92.78 close. [WORKED_EXAMPLE.md](WORKED_EXAMPLE.md), step 10,
works this out from the ten 10-K figures.

**The tornado: which assumption matters most here.** Beside the scenarios
the card draws a tornado chart. It answers a simple question: if I am a
little wrong about one input, how much does the value change?

- Each of the eleven assumptions is moved down and up by a stated step while
  the other ten stay at the sliders: revenue growth, operating margin, tax
  rate and working capital by 2 percentage points, the reinvestment rate and
  the debt weight by 5 points, the equity risk premium, the cost of debt and
  stock-based compensation by 1 point, terminal growth by half a point and
  beta by 0.2. Where the stock pay share is not a separate line (the switch
  on for a company whose margin already holds it, or off for one whose
  reinvestment comes from reported free cash flow) its row has no swing and
  says why. A step that
  would leave the slider's range stops at its end (a debt weight of 0% cannot
  go lower).
- Each row is two bars that start at the base DCF value: a blue one to the
  value with the input at its low end and an orange one to the value at its
  high end. The row's label gives both inputs, so the colours are not the
  only way to read it.
- Rows are sorted by the swing, the distance between the two values, so the
  assumption that matters most is at the top and the shape looks like a
  tornado. If the WACC would fall to or below terminal growth at one end,
  that end has no value and the row says why; it goes to the bottom.
- The table and the chart are redrawn on every slider move, so moving one
  assumption shows how the importance of the others changes.

The steps are round amounts an analyst might argue about, not equally likely
moves: a 2-point change in margin is a small change for a software company
and a big one for a grocer. So a long bar means "this input is worth getting
right", not "this input is the most uncertain". For Coca-Cola on the
defaults, beta tops the chart: 0.04 to 0.44 moves the value from $82.33 to
$44.43, because its low beta of 0.24 puts the WACC only 3.38 points above
terminal growth, where every change in the rate is magnified. Terminal growth
is second and the sales forecast only third. The debt weight raises the
value as it goes up because the model keeps the cost of equity and of debt
fixed as the weight changes; in practice more debt makes both dearer.
WORKED_EXAMPLE.md, step 11, checks two rows by hand: the terminal growth row
equals two cells of the sensitivity grid, and the beta row equals steps 6
and 7 rerun at a 6.78% WACC.

A test checks every tornado bar of a toy company whose value has a closed
form: revenue 1,000, margin 20%, tax 25%, no growth, nothing reinvested, all
equity at 9%, so free cash flow is 150 a year for ever and a share is worth
150 / 9% / 100 = $16.67. A margin of 18% gives 135 / 9% / 100 = $15.00 and
22% gives $18.33; a beta of 0.8 makes the WACC 8% and the value $18.75; with
no debt the cost of debt changes nothing. All twenty ends agree with the
formulas, and every bar starts at the base DCF.

**The waterfall: what moved the value from the default to yours.** The
tornado looks at small moves around one point. Once a reader has moved
several sliders to their own case, the question is different: the value
went from the default to mine, which change did it? Right under the result
the card draws a waterfall: the default value as a bar from zero, then one
floating bar per assumption moved from its default (in the sliders' order,
green up, red down), then the value at the sliders as a bar from zero. The
hover on a bar gives the assumption's default and its slider value and the
running value after it; 'Show data' lists the same numbers. The switches
count as assumptions too, so the bars always add up to the change.

The hard part is that assumptions interact. A higher margin is worth more
when sales grow faster, because there are more sales to earn it on.
Coca-Cola's default value is $58.35. Raise revenue growth from 3.69% to
5.50% alone and it is $64.00 (+$5.65); raise the operating margin from
24.91% to 27.50% alone and it is $65.19 (+$6.84); do both and it is $71.42
(+$13.08), which is $0.58 more than the two moves alone. Who gets the
$0.58? Moving growth first and margin second gives growth $5.65 and margin
$7.42; the other order gives growth $6.23 and margin $6.84. Neither order is
the right one, so the card uses the average over every order, the Shapley
value from game theory: growth $5.94 and margin $7.13, which add up to
$13.08 exactly. With more sliders moved there are more orders (24 for four
assumptions), and the program does not walk them one by one: it values the
DCF once for every combination of moved and unmoved assumptions (2 x 2 x
... = 2^n, 8,192 for all eleven sliders and both switches) and weighs each
assumption's effect in each combination by how many orders pass through it.
That takes well under a second even with everything moved. Three things
follow and are tested: the bars add up to the change from the default
(within $0.000000001 on the 55 companies with a full default DCF, at two
random positions of every slider and switch each), one moved slider gets the
whole change, and two assumptions whose effects multiply share the extra
part equally. The toy company for the last one is simple enough for paper:
revenue 1,000 that never grows, nothing reinvested, all equity at 10%, so
the value is the after-tax profit divided by 10%, 10,000 x margin x (1 -
tax). Moving the margin from 20% to 30% and the tax rate from 25% to 20%
takes it from 1,500 to 2,400: the margin alone adds 750, the tax cut alone
100, and the 50 left over (10,000 x 0.10 x 0.05) is split 25 and 25, so the
margin gets 775 and the tax rate 125.

A slider still at its default counts as not moved and gets no bar (the
slider shows the default rounded to four decimals; the card now uses the
unrounded default for it, as the residual income card already did, so the
DCF at untouched sliders is the default value to the cent). If some
combination of moved assumptions puts the WACC at or below terminal growth,
that combination has no value and the card says which one instead of
drawing bars that would not add up. The bars move smoothly when a slider
moves (the design system's 200 ms), not at all when the device asks for
reduced motion, and are redrawn at once when a bar comes or goes, since the
chart library leaves a new row undrawn during an animation. The residual
income card of a bank or insurer has the same waterfall over its four
sliders: raising JPMorgan's ROE from 14.07% to 16.00% and lowering its cost
of equity from 10.23% to 9.25% takes its value from $179.34 to $221.76, of
which ROE gives $27.21 and the cost of equity $15.21.

**How it is checked.** A test values a toy company by hand: revenue 1,000
growing 10% a year, margin 20%, tax 25%, reinvestment 40%, discount rate 10%,
terminal growth 2%. Because growth equals the discount rate, every year's
cash flow is worth exactly 90 today, so years 1-5 are worth 450; the terminal
value today is 90 x 1.02 / 0.08 = 1,147.5; less debt 300 plus cash 100 over
10 shares gives exactly 139.75 per share, and the code agrees. Two more toy
cases reduce to textbook formulas (cash flow growing at one rate for ever:
value = next year's cash flow / (rate - growth); no growth: cash flow /
rate). A second toy firm has a WACC that can be worked on paper: Treasury
4% + beta 1.2 x premium 5% = 10% cost of equity, an 8% cost of debt at 25%
tax = 6% after tax, a 25% debt weight, so WACC = 75% x 10% + 25% x 6% = 9%.
Its revenue of 1,000 grows 4% for ever with a 20% margin, 25% reinvestment
and working capital of 15% of revenue: year 1 NOPAT is 1,040 x 20% x 75% =
156, capex beyond depreciation 39, more working capital 15% x 40 = 6, so
free cash flow is 111, growing 4% a year, and the firm is worth 111 / (9% -
4%) = 2,220, or 202 a share; the code agrees to the last digit. Beta is
checked twice: on made-up monthly returns built to give exactly 1.5
(covariance 382.5 over variance 255, in hundredths of a percent squared),
and on Coca-Cola's 61 month-end closes, stored as a test fixture and
recomputed by hand (0.028425 / 0.119418 = 0.238). The grid centre is checked
against the base case for every company with a full default DCF (55 of 55),
and Apple's defaults are checked against the figures above. One slider move
(DCF, grid, scenarios, tornado, the four peer multiples and the 52-week
range) takes a median 23.0 ms (16.7 ms when five years of closes were
stored); reading the five peers' figures and closes, with their bridge
lines, is most of it. Every
tornado of the 55 companies with a full default DCF is centred on its base
DCF; beta tops 20 of them, the equity risk premium and the operating margin
15 each, the reinvestment rate 3 and stock-based compensation 2 (two of the
12 companies where it is a separate line).

### Monte Carlo: the value when the assumptions move together

The sensitivity grid moves two assumptions, the tornado one at a time, and
the scenarios two together. In real life the five inputs that matter most
are all uncertain at once. The Monte Carlo panel under the tornado asks: if
each of them could land anywhere in a sensible range, what does the spread
of values look like?

**The ranges.** Five inputs are drawn: revenue growth, operating margin,
reinvestment rate, the WACC and terminal growth. Each gets a lowest value, a
most likely value and a highest value, and none of them is new: they are the
ranges the card already shows.

- Growth and margin run from the bear to the bull scenario (the 25th and
  75th percentile of the company's own years, above). If the slider sits
  outside that band the range is widened to take it in. A company with fewer
  than five filed years has no scenarios and uses the tornado's 2 points
  either way.
- The reinvestment rate uses the tornado's 5 points either way.
- The WACC and terminal growth run 1 point either way, the edges of the
  sensitivity grid.
- The most likely value is always the slider (for the WACC, the WACC the
  sliders give), so moving a slider moves the whole distribution.

**The draws.** Between the low, most likely and high value the program uses
a triangle: the chance is highest at the most likely value and falls in a
straight line to zero at both ends. It is the simplest shape that needs only
those three numbers, and its average is easy to state, (low + most likely +
high) / 3. Each input is drawn 10,000 times, and each set of five draws is
one full DCF with every other assumption at the sliders. That gives 10,000
values per share.

Growth and margin are not drawn separately. In a year when sales grow fast,
fixed costs are spread over more sales and margins tend to widen, so the
panel draws them with a rank correlation of 0.5: when growth is drawn high,
margin tends to be drawn high too, though not always. The method is called a
Gaussian copula: draw two bell-curve numbers that move together, turn each
into a percentile (0 to 100%), and read that percentile off the input's own
triangle. A percentile keeps its order through every step, so the order of
the draws (which is what a rank correlation measures) is linked exactly as
set, whatever the shape of the triangles. The bell-curve correlation that
gives a rank correlation of 0.5 is 2 x sin(pi x 0.5 / 6) = 0.518. The other
three inputs are drawn independently.

A DCF has no value when terminal growth is at or above the WACC (the cash
flow would grow faster than it is discounted, for ever). Such a draw is
thrown away and drawn again, and the panel prints how many were. With the
default sliders none of the 55 companies needs one, because their WACC is
more than 2 points above terminal growth; moving the sliders closer together
makes some.

The random numbers come from a generator started from a fixed seed (163),
so the same sliders always give the same 10,000 values, the same chart and
the same figures.

**What the panel shows.**

- Top: how many runs land at each value per share, in 40 equal bins from
  the 1st to the 99th percentile of the runs. The 1% at each end are left
  off the chart only, so a few extreme runs do not squash the rest; every
  figure counts them. Below it, on the same value axis: the share of all
  runs at or below each value (the cumulative curve). Read across from 50%
  to find the median, from 90% to find the value that only one run in ten
  beats.
- Lines through both panels mark the close, the card's base case (the DCF
  at the sliders) and the 10th, 50th and 90th percentiles. Eight runs in ten
  fall between the 10th and the 90th.
- The figures: the percentiles, the mean, the standard deviation and the
  sampling error of the mean (standard deviation / square root of 10,000:
  how far the mean could move with a different seed), the share of runs
  worth more than the close, the redraws, and the rank correlation the draws
  actually reached beside the 0.5 that was set.
- The contribution chart: for each input, the rank correlation of its
  10,000 draws with the 10,000 values. +1 would mean the value always rises
  with it, -1 that it always falls, 0 that it says nothing. Because growth
  and margin move together, each carries some of the other's effect, so the
  bars are "how closely the value follows this input", not shares that add
  up to 100%.
- The ranges table, with where each low and high comes from, and a 'Show
  data' table under each chart.

**Coca-Cola on the defaults.** The runs give a 10th percentile of $38.75,
a median of $54.36 and a 90th percentile of $76.12; the mean is $56.29 with
a standard deviation of $15.07, so the sampling error of the mean is $0.15.
Only 2.1% of the runs are worth more than the $92.78 close. The card's base
case, $58.35, sits at the 60th percentile, above the median: Coca-Cola's
bear growth year (-5.28%, from selling its bottlers in 2017 and 2018) pulls
the growth triangle far down while its bull year is only 8.65%, so the
average growth drawn is (-5.28% + 3.69% + 8.65%) / 3 = 2.35%, below the
3.69% slider. The value follows revenue growth most closely (+0.66), then
the WACC (-0.51), terminal growth (+0.47) and the margin (+0.44); the
reinvestment rate barely matters (-0.10). The draws reached a rank
correlation of 0.488 between growth and margin against the 0.5 set.

The same is true more widely: on the defaults the close lies between the
10th and 90th percentile for 11 of the 55 companies, and the median share of
runs above the close is 0.1%. That is the DCF's verdict, not a new one: the
same defaults put most of these values below their prices (README, Results).
The simulation shows that moving the five main inputs together across their
usual ranges is not enough to close that gap for most of them.

**How it is checked.** Four tests are the issue's own conditions.

- With every range set to zero width (low = most likely = high), every one
  of the 10,000 runs equals the card's DCF exactly, to the last bit, for a
  plain toy company and for one with debt, working capital, stock pay added
  back and mid-year discounting.
- A toy company whose value is a straight line in one input, worked by hand:
  revenue 100 that never grows, no tax, nothing reinvested, no debt, one
  share, a 10% WACC and no terminal growth. Its free cash flow is 100 x
  margin for ever, so its value is 100 x margin / 10% = 1,000 x margin. With
  the margin drawn from a triangle of 10%, 20% and 36%, the margin's mean is
  (0.10 + 0.20 + 0.36) / 3 = 0.22 and its variance (0.01 + 0.04 + 0.1296 -
  0.02 - 0.036 - 0.072) / 18 = 0.002867, so the value's mean is 220 and its
  variance 1,000^2 x 0.002867 = 2,866.67 (a standard deviation of 53.54).
  With 10,000 runs the sampling error is 53.54 / 100 = 0.535 for the mean
  and 2,866.67 x sqrt(1.4 / 10,000) = 33.9 for the variance (a triangle's
  fourth moment is 2.4 times its variance squared). The simulated mean and
  variance are each within three of those errors.
- The same seed gives the same percentiles, and another seed other ones.
- The rank correlation the draws reach is within 0.02 of the setting for
  settings of -0.4, 0, 0.3, 0.5 and 0.8, with even and with lopsided
  triangles; on the stored data, the worst of the 55 companies is 0.0123
  away.

Every run is also checked against the card's own DCF on its five inputs, and
the view trace (section 14) draws the 10,000 runs again and recomputes every
printed figure in plain Python: the percentiles, mean, standard deviation,
share above the close, the rank correlations, each bar's count of runs and
each point of the cumulative curve, for all 55 companies with a full
default. The workbook's Simulation sheet holds the five ranges, the 10,000
runs as data (Excel cannot draw the same random numbers) and the
percentiles, mean, standard deviation and share above the close as formulas
over them, which the workbook tests recalculate to the cent.

Simulating all 55 companies with a full default DCF, 10,000 runs each, takes
0.11 s on the machine in the README (2.0 ms for one company), because the
10,000 DCFs are computed as columns of numbers at once rather than one by
one.

### Reverse DCF: what the price already expects

The DCF goes from assumptions to a value. An analyst reading a share price
often goes the other way: "the market pays $92.78 for Coca-Cola; what does
the business have to do to be worth that?". The reverse DCF answers that for
the two assumptions people argue about most, one at a time:

- **Implied revenue growth.** Keep every slider where it is, including the
  operating margin, and find the yearly revenue growth over the five
  explicit years at which the DCF value per share equals the latest close.
- **Implied operating margin.** Put growth back at its slider and find the
  operating margin at which the value equals the close.

The card under the DCF result shows both next to the slider value, the
default and what the company actually did over its last three fiscal years
(compound revenue growth, and total operating income over total revenue),
and says it in a sentence, for example "the price implies 13.2% revenue
growth a year for five years; the company grew 3.7% a year over three years
(FY2022-FY2025)". Move any other slider and both are solved again. The
printable summary prints the same pair at the default assumptions.

The 3D view in the section above already shows the margin the price needs
and the terminal growth it needs. What it does not show is the growth of the
next five years, which is where most of the argument about a company is.

**How it is solved: bisection.** There is no neat formula for the growth,
because growth enters every year as (1 + g) to the power 1 to 5. So the code
searches, the way you would by hand with a calculator:

1. Walk the range in 1-point steps (growth from -50% to +100% a year, margin
   from -100% to +100%) and work out the DCF value at each step. Find the
   first step where the value goes from below the close to above it (or the
   other way). The answer lies inside that step.
2. Try the middle of the step. If the value there is still on the same side
   of the close as the left end, the answer is in the right half; otherwise
   in the left half. Keep that half.
3. Repeat until the step is narrower than 0.0000000001 (10^-10, a
   hundred-millionth of a percentage point). From a 1-point step that takes
   27 halvings.

Each halving keeps a piece that still has the close between its two ends,
so the search cannot wander off. If the value never crosses the close
anywhere in the range, the card says "no solution in range" and gives the
value at both ends, so you see which way it misses: even 100% growth a year
for five years, or a 100% operating margin, would not reach the price on
these other assumptions. The ranges are wider than the sliders on purpose:
a price often asks for more than a slider allows, and "the price implies 30%
a year" is still an answer worth reading. A margin above 100% of revenue is
impossible, so a price out of reach at 100% cannot be met by margin alone.

**Coca-Cola, by hand** (close $92.78 on 21 December 2026, default DCF $58.35
at a 5.88% WACC, defaults 3.7% growth and 24.9% margin). On the 1-point walk
the value is $91.77 at 13% growth and $96.06 at 14%, so the answer is
between them. The middle, 13.5%, gives $93.90, above the close, so keep 13%
to 13.5%; its middle, 13.25%, gives $92.83, still above, so keep 13% to
13.25%; and so on. After 27 halvings the growth is 13.24%: the price asks
Coca-Cola to grow revenue 13.2% a year for five years, against 3.7% a year
over FY2022-FY2025. With growth back at 3.7%, the price asks for a 37.9%
operating margin, against 24.9% over FY2023-FY2025 (the same 37.9% the 3D
view finds with its straight-line formula). Put 13.24% into the growth
slider and the card shows $92.78.

**How it is tested.** A toy company with no tax, reinvestment, working
capital, debt or cash and terminal growth 0 has a closed form: when revenue
grows at exactly the discount rate r, every year's cash flow is worth the
same today, R x m, and the terminal value is worth R x m / r, so the firm is
worth R x m x (5 + 1 / r). With revenue 1,000, a 20% margin, r = 7.73% and
100 shares, a close of $35.873221 must imply growth of exactly 7.73%; the
test recovers it to within 10^-6 (in fact within 10^-10). The same toy's
margin is checked against the straight-line formula. For every one of the 55
priced companies with a full default, each solved value is put back into the
DCF and must give the close within one cent (the largest gap is $0.0000026);
where there is no solution, the test checks that the value at both ends of
the range is on the same side of the close. A toy priced at $10,000 a share
checks the "no solution in range" wording. On the printable summary each
printed implied value is checked by putting the two ends of its rounding
interval into the DCF: the close must lie between the two values.

**What it says across the companies.** On the defaults the close implies a
growth rate inside the range for 52 of the 55 priced companies with a full
default (median 23.4% a year); for 41 of those 52 that is faster than the
company grew over its own last three years. A margin is implied for 46, and
for 37 of them it is above the company's own three-year margin. Read this as
the section above does: the defaults are mechanical (a beta from five years
of returns, a 5% premium, five years then 2.5% for ever), and a market that
discounts at a lower rate or expects growth to last longer than five years
shows up here as "growth well above history". AMD, Intel and Tesla have no
implied growth in range: Intel's default cash flow is negative, so faster
growth lowers its value, and AMD's and Tesla's values stay far below their
closes at any growth from -50% to +100%. `python -m equity_desk.bench`
prints these counts.

### Checking the terminal value against what peers trade at

**The problem.** The terminal value is the price of everything after year
five, and for most companies here it is three quarters of the enterprise
value or more (85.3% for Coca-Cola). It comes from one line, free cash flow
in year six divided by (WACC - terminal growth), so it is easy to accept a
2.5% growth rate without asking what it means in money. An analyst checks it
the other way round: what multiple of earnings does that terminal value pay
for the business, and is that a multiple companies like it actually trade at?

**What the card shows.** Under the football field, a table puts two terminal
values side by side.

- *Perpetuity growth* is the DCF's own: the slider's terminal growth. Next to
  it are the multiples it implies at the end of year five: terminal value /
  year-5 EBITDA and terminal value / year-5 EBIT. Year-5 EBIT is year-5
  revenue x the operating margin slider; year-5 EBITDA adds depreciation and
  amortisation at its share of revenue over the last three fiscal years (the
  same rule as the projection).
- *Exit multiple* replaces the terminal value with the median EV/EBITDA of
  the five nearest peers x year-5 EBITDA, and works out the terminal growth
  that value would need. The growth has a closed form. With C the year-5 cash
  before working capital and W the year-5 working capital (the two parts of
  the year-6 cash flow, C x (1 + g) - W x g), terminal value = year-6 cash /
  (r - g) rearranges to

      g = (TV x r - C) / (TV + C - W)

  and putting that g back into the DCF gives the same terminal value; the
  tests do exactly that for toy companies and for Coca-Cola.

Both columns then give the terminal value today, its share of enterprise
value, the enterprise value and the value per share. When the two terminal
values are more than 20% apart (`valuation.EXIT_BAND`) a sentence says so in
bold: one of the two inputs is out of line with the other. Below the table a
grid gives the value per share at five WACCs (the sensitivity grid's rows)
and five exit multiples (the peers' median x 0.8, 0.9, 1, 1.1 and 1.2), with
the numbers behind it in its "Show data" table.

**Coca-Cola** (WORKED_EXAMPLE step 14): 2.5% growth at a 5.88% WACC pays
20.7 times year-5 EBITDA. Its only peer with an EV/EBITDA is Verizon at
7.3x; at that multiple the terminal value is 64.6% lower, which a terminal
growth of -3.06% a year would give, and the value per share falls from $58.35
to $21.89. The check does not say which is right. A single telecom is a poor
comparison for a drinks company that itself trades at 31.5x EBIT; what it
shows is how much growth the default already assumes.

**Which EV/EBITDA.** The football field's EV/EBITDA counts a peer's operating
leases on both sides when it tags them (section 8, the bridge). The exit
multiple does not: the DCF's free cash flow is after the rent and its
enterprise value has no lease liability, so the matching multiple is plain
enterprise value / (operating income + depreciation and amortisation). For
Verizon the two differ: 7.3x plain, against (348,359 + lease liability
23,493) / (47,608 + lease cost 5,731) = 6.97x in the football field.

**When it says 'not meaningful'.** No depreciation line in the last three
years means no EBITDA, so no EV/EBITDA is implied and there is no exit
column; the card names the years (Microsoft, Tesla and 10 others of the 51
non-finance companies whose default DCF runs). A peer whose EBITDA or
enterprise value is missing or negative is left out of the median and named;
if none is left the exit column reads "not meaningful" with each peer's
reason (Synopsys). A negative year-5 EBIT or EBITDA gives no multiple of it.

**Across the companies** (default assumptions): the implied EV/EBITDA has a
median of 9.6x over 39 companies (1.7x for Amazon, whose heavy reinvestment
leaves little cash for the terminal value, to 22.8x), the implied EV/EBIT a
median of 10.4x over 50. For 38 companies there is an exit multiple too; in
34 of them the two terminal values are more than 20% apart, and the median
terminal growth the peers' multiple implies is 4.81%, above the 2.5% default:
peers mostly trade at higher multiples than 2.5% growth at these WACCs pays.

**In the workbook.** The DCF sheet's rows 41 to 55 hold the same check as
formulas (year-5 EBIT and EBITDA, both implied multiples, the exit terminal
value, the growth it implies, its value today, enterprise value, value per
share, the gap and "differ" or "agree"), and an Exit sensitivity sheet holds
the grid; the D&A share, the peers' median and the steps are inputs on the
Inputs sheet. The printable summary prints the two implied multiples.

### Is the cost of debt realistic? A synthetic credit rating

**The problem.** The DCF's default cost of debt is interest expense over
the average debt of the last two balance sheets. That is what the company
paid last year, not what it would pay to borrow today. Most large companies
borrow with fixed-rate bonds that run for ten or thirty years, so a company
that sold bonds at 2% in 2021 still shows about 2% in 2025, after the
10-year Treasury itself has gone above 4%. The WACC then treats the debt as
cheaper and safer than a lender would.

**The cross-check.** Credit analysts ask a simpler question: how easily
does this year's profit pay this year's interest?

    interest coverage = operating income (EBIT) / interest expense

Coverage of 8 means the year's operating profit could pay the interest
eight times over; coverage of 1.5 means a bad year could leave too little.
Rating agencies weigh much more than this one ratio, but coverage explains a
large part of the ratings they give. Aswath Damodaran (NYU Stern) publishes
a table, each January, of the rating that companies with a given coverage
tend to have, and the extra yield (the *default spread*) that bonds with
that rating pay over Treasuries. The project keeps the table for large
non-financial firms, data as of January 2026, in
`data/reference/coverage_ratings.csv` with its web address and the date it
was copied (2026-12-27). A coverage of 6.5 to just under 8.5 is Aa2/AA with
a 0.55% spread; 1.25 to just under 1.5 is B3/B-, 5.09%; below 0.2 (a loss,
for instance) is D2/D, 19%.

The *synthetic* cost of debt is then what a company with that rating would
pay today:

    synthetic cost of debt = 10-year Treasury on the DCF's date + default spread

**The edges.** The page prints each band as "greater than" one number and
"up to" another (2.25 to 2.49999 for Ba1/BB+, then 2.5 for Baa2/BBB). The
project reads it as the page's own spreadsheet does: a coverage at or above
a band's first number and below the next band's takes that band, so 2.5
exactly is Baa2/BBB and 2.4999999 is Ba1/BB+. The tests check every edge at
the edge and a hair on either side, in the SQL and in Python.

**Coca-Cola, fiscal 2025.** Operating income $13,762m / interest expense
$1,654m = 8.32x, just under the 8.5 that would make it Aaa/AAA, so Aa2/AA
and a 0.55% spread. With the 10-year Treasury at 5.02% on 21 December 2026,
the synthetic cost of debt is 5.02% + 0.55% = 5.57%. The DCF's default is
$1,654m / average debt ($44,522m and $45,492m, average $45,007m) = 3.67%.
The two are 1.90 points apart, so the card says why they can differ.

**CVS Health, a highly levered company.** Operating income $4,660m /
interest expense $3,119m = 1.49x, just under 1.5, so B3/B- and a 5.09%
spread: 5.02% + 5.09% = 10.11%, against 4.77% from interest over average
debt. Its net debt ($64,570m debt - $8,453m cash = $56,117m) is 6.1 times
its EBITDA ($4,660m + $4,606m depreciation = $9,266m). A year earlier its
coverage was 2.88x (Baa2/BBB): one weak year moves the rating a long way.

**Why the two can differ, and which way.** The card writes a sentence when
they are more than one percentage point apart:
- *Interest over average debt below the synthetic rate*: the bonds are
  fixed-rate and were sold when rates were lower; interest on money spent
  building plants or towers is *capitalised* (added to the cost of the
  asset) instead of being expensed, so the income statement shows less of
  it; or debt raised late in the year has paid only a few months' interest
  but counts in the year-end balance.
- *Interest over average debt above the synthetic rate*: older bonds carry
  coupons above today's rates; the interest line holds more than bond
  coupons (fees, interest on leases or taxes, hedging losses); floating-rate
  debt reset higher; or debt repaid late in the year is in the interest but
  not in the year-end balance. And a rating from coverage alone cannot see
  everything an agency would, such as how steady the profit is.

**The switch.** "Synthetic cost of debt" under the sliders puts the
synthetic rate into the WACC in place of the cost of debt slider (off by
default). For CVS it raises the WACC from 6.25% to 7.93% and lowers the
value per share from $181.08 to $112.00; for Coca-Cola, whose debt weight is
only 10%, from $58.35 to $55.37. The waterfall shows the switch as its own
bar, the tornado's cost of debt bar says the slider does nothing while the
switch is on, the projection charges interest at the synthetic rate, and
the workbook carries it: the Inputs sheet holds EBIT, interest expense and
the whole rating table, and works out the coverage, the rating and the
spread with LOOKUP formulas, the synthetic cost of debt as RiskFree +
spread, and `DebtCost` = IF(UseSyntheticDebt = 1, synthetic, slider), which
the DCF and Projection sheets use.

**Two more debt measures.** Beside the coverage the card shows, for every
fiscal year:
- *net debt / EBITDA*: debt less cash, over operating income plus
  depreciation and amortisation; roughly how many years of operating cash
  profit it would take to repay the debt. Not computed when EBITDA is zero
  or negative.
- *debt / capital*: debt over debt plus book equity; the share of the money
  put into the business that lenders provided. Not computed when book
  equity is zero or negative (McDonald's and others that have bought back
  more shares than their retained profit): debt is then more than all the
  capital and the ratio says nothing.

**When there is no rating.** No interest expense tagged (Apple), interest
of $0 (Palo Alto Networks in fiscal 2026), interest tagged as a negative
number (Disney's InterestExpense facts are negative, -$1,906m in fiscal
2026, so the sign cannot be trusted), or no operating income line
(Johnson & Johnson): the card says which, and the switch changes nothing.
Banks, brokers and insurers get no coverage at all, with the reason: for a
bank, interest is what it pays on the deposits it lends out, its cost of
goods rather than a sign of credit risk; for an insurer, what it owes
policyholders is far larger than its debt and never passes through interest
expense; and the app values all of them, and real-estate filers, by
residual income, where there is no cost of debt to check.

**Did it help in the backtest?** On the 287 past 10-Ks with a coverage
(section 9), the median absolute gap between the DCF and the price two years
later is 61.8% with the switch on and 61.8% with it off: the cost of debt
moves the value of a few heavily indebted companies, not the typical case.
The median synthetic rate was 3.28% against 3.71% from interest over
average debt, the synthetic higher in 116 of the 287. The backtest uses the
2026 table for every year, since earlier years' spreads are not stored, so
it tests the method rather than what the table said on each date.

### Does growth pay? Return on capital against its cost

**The idea in one line.** A business creates value only when the money
invested in it earns more than that money costs. Growing is not enough: a
company that earns 5% on capital that costs 8% destroys value faster the
faster it grows.

**The return: ROIC.** Return on invested capital is after-tax operating
profit (NOPAT) over the money put into the business by shareholders and
lenders, less the cash it is not using:

    NOPAT            = operating income x (1 - income tax / income before tax)
    invested capital = equity + long-term debt + short-term debt - cash
    ROIC             = NOPAT / average of this year end's and last year end's invested capital

This is the ratio table's ROIC (section 3) on the average of the two year
ends rather than the year end alone, because profit is earned over the year
on whatever capital was there during it.

**The cost: the WACC at that year end.** The cost of the capital is the
DCF's WACC (section 8), the return lenders and shareholders together ask
for. For each past fiscal year the app works it out as the DCF would have
on that year's last day, with nothing it could not have known then: the
10-year Treasury of that day (or the last trading day before), the beta of
the 60 monthly returns up to that month, the year's interest over its
average debt and its tax rate, and the debt weight on that day's close
times the last share count filed by then. Where fewer than 60 months of
prices are stored (the prices start in December 2016, so fiscal years
before late 2021) the DCF's own fallback applies, a beta of 1, and the
card says so. A test runs the DCF's own default functions on the data cut
at every year end and gets the same WACC for all 765 company-years.

**Economic profit.** The difference, in dollars:

    economic profit = (ROIC - WACC) x average invested capital
                    = NOPAT - WACC x average invested capital

It is the profit left after charging the business for all its capital,
equity included. Accounting profit charges only for the debt (interest);
shareholders' money looks free. Economic profit charges for it at the rate
shareholders expect.

**Coca-Cola, fiscal 2025.** NOPAT $11,301m on average invested capital of
$62,971m is a ROIC of 17.9%. The WACC on 31 December 2025 was 5.7%: a
Treasury of 4.18%, a beta of 0.39 and debt at 13% of the capital. So
economic profit was (17.9% - 5.7%) x $62,971m = $7,705m. In eight of the
nine years with both figures ROIC was above the WACC; the exception is
2017, when the US tax reform charge took 81% of pre-tax income. The worked
example (step 17) does every step by hand.

**The Company view.** The card "Return on capital against its cost" draws
ROIC and the WACC as two lines over the stored years. The gap between them
is shaded green where ROIC is above the WACC and red where it is below; where
the lines cross between two years the shading is split at the crossing, so
each colour sits only on its own side. A year missing either figure is a
gap, never a zero, and the table under the chart gives the reason (no
operating income line, a loss year whose tax rate means nothing, average
invested capital at or below zero, no debt line or no Treasury yield yet).
Banks, insurers, brokers and real-estate filers get no card: their debt and
deposits are raw material, not capital, and the app values them by residual
income. Of the 76 other companies, 45 made an economic profit in their
latest year with both figures, 7 an economic loss, and 24 lack one of the
two in their latest year.

**What the DCF's sliders ask of new capital.** The DCF grows revenue at g
and puts back a share of NOPAT each year: capex beyond depreciation (the
reinvestment slider) plus the working capital the extra revenue ties up.
Call that share R. Because NOPAT grows with revenue, next year's NOPAT is
higher by g x this year's NOPAT, and dividing by what was reinvested gives
the return each new dollar must earn:

    R                     = reinvestment rate + w x g / ((1 + g) x operating margin x (1 - tax))
    return on new capital = g / R

This is the identity *growth = reinvestment rate x return on new capital*,
read backwards. 10% growth on 15% reinvested means each new dollar must
earn 67% a year. The card sets that beside the company's own record (its
median ROIC over the stored years, and the latest) and writes a warning
when the implied return is more than twice or less than half the median:
more than twice, the sliders ask for growth the company's own returns
cannot fund; less than half, they reinvest far more than the growth needs.
It also says what would agree: at the median ROIC, the same reinvestment
funds R x ROIC of growth, and the growth needs g / ROIC of NOPAT reinvested.
For Coca-Cola's defaults (3.69% growth on 9.05% reinvested) the return on
new capital is 40.7%, 2.79 times its 14.61% median ROIC, so the card warns:
at 14.61% the reinvestment funds about 1.3% growth.

Three cases have no finite answer, and the card says which: growth with
nothing reinvested (or with capital released, as when suppliers finance
growth through negative working capital), which would need an unlimited
return and is warned about; no growth and no reinvestment, which asks
nothing of new capital; and an operating margin at or below zero, where
there is no NOPAT to grow. Shrinking revenue while still reinvesting gives
a negative return on new capital, money put in while profit falls, and is
warned about as well.

On the default sliders of the 51 non-financial companies whose DCF runs
with no slider set: 13 imply more than twice their median ROIC, 6 less than
half, 9 fall within the band, 21 grow while reinvesting nothing or
releasing capital, and 2 have no positive after-tax margin. Many of the 21
are companies such as Apple whose capex barely exceeds depreciation and
whose suppliers fund their working capital: the default reinvestment
(capex beyond depreciation) understates what growth costs them, which is
exactly the inconsistency the check exists to show.

### The three statements behind the DCF

The DCF values one number a year, free cash flow. That hides whether the
assumptions describe a business that makes sense: does cash pile up with
nowhere to go, does debt run away from equity, does the return on equity
drift to something no company earns? An analyst answers that by projecting
the three statements together, linked so that every dollar shows up in
each statement it touches. The Projection card under the DCF does that for
the five projected years, starting from the latest 10-K, and follows the
DCF's sliders and switches.

**How the statements link, in plain English.**

1. *The income statement.* Revenue and operating income are the DCF's
   (revenue growing at the growth slider, times the operating margin).
   Interest paid is the cost of debt slider times the debt at the start of
   the year. Interest earned is a rate from the filings times the cash and
   short-term investments at the start of the year. Other non-operating
   income (stakes in other companies, investment gains, pension items) is
   its usual share of revenue. Tax is the tax rate on what is left. What
   remains is net income.
2. *The cash flow statement starts from net income.* It adds back
   depreciation, because depreciation is a cost on the income statement
   but no cash leaves that year; subtracts the extra cash tied up in
   working capital; subtracts capex; adds new borrowing; and subtracts the
   dividends and the shares bought back. The total is the change in cash.
3. *The balance sheet takes its cash from the cash flow statement*, never
   from a formula of its own. Net property, plant and equipment grows by
   capex and shrinks by depreciation. Working capital grows by the amount
   the cash flow statement subtracted. Equity grows by net income and
   shrinks by dividends and buybacks. Debt is whatever the cash flow
   statement borrowed.

Because cash is the only plug and it comes from the cash flow statement,
the balance sheet balances only if each of those links is right: a dollar
of net income that reached equity but not cash, or capex that left cash
but never reached PP&E, would show as a gap. The card prints the gap for
every year, and the tests require it to be under $1.

**Why interest is on the opening balance.** Try it the other way. Suppose
interest were earned on the average of the year's opening and closing cash.
The closing cash depends on net income, net income depends on interest, and
interest depends on the closing cash. Each number needs the other two first:
a circular reference. Excel refuses such a formula unless "iterative
calculation" is switched on, and then it guesses, recalculates and guesses
again until the numbers stop moving. That can hide mistakes (one #REF! in the
loop feeds itself and stays after the cause is fixed), it can settle on a
different number on another machine, and nobody can follow it with a pencil.

The opening balance is known before the year starts, so every line can be
worked once, top to bottom: interest, net income, cash. Coca-Cola's FY2026
interest income is 7.84% x the $13,872m it opened with = $1,087m, whatever
happens during the year. The price is a small delay: cash that arrives
during FY2026 starts earning in FY2027. Coca-Cola's cash grows by $2,669m
that year, so averaging would add about 7.84% x half of that, $105m before
tax or 0.7% of income before tax. The same rule holds for interest on the debt.

**Where each assumption comes from.** Seven are the DCF's sliders
(growth, margin, tax, reinvestment, working capital, stock pay, cost of
debt), so a slider move changes the DCF and the statements together. Six
are read from the filings by stated rules:

- depreciation is its share of revenue over the last three fiscal years,
  and capex is that depreciation plus the DCF's "capex beyond
  depreciation" (NOPAT x reinvestment rate), so capex - depreciation is
  exactly what the DCF reinvests;
- dividends are net income times the payout ratio of the last three years
  (dividends paid / net income; none in a loss year; 0%, said so, when no
  dividends are tagged, as at Amazon or Netflix);
- debt stays at its last ratio to revenue, so the company borrows more as
  it grows, and pays interest on the debt it starts each year with;
- the interest rate on cash is interest income / the average of the year's
  opening and closing cash and short-term investments, the middle value of
  the last three years. The middle value (the median) ignores one odd year:
  Williams's three rates are 6.9%, 6.1% and 65%, the last because its cash
  had run down to almost nothing. Short-term investments count because the
  interest comes from them too: Alphabet's $4,337m over its cash alone would
  be 16%, over both it is 3.90%. A company that no longer tags interest
  income (Apple since fiscal 2024) earns the 3-month Treasury bill yield,
  4.45% on 21 December 2026;
- other non-operating income is what is left between operating income and
  income before tax once both interest lines are taken out, as a share of
  revenue over three years. Where interest income or expense is not tagged
  the two cannot be separated from the rest, so the share is 0% and says
  so: holding the lump would count interest twice;
- buybacks are the share of net income spent on repurchases over three years
  (from the capital allocation table of section 3's card), none in a loss
  year and never more than the cash there is.

Other income is the least predictable line. Alphabet's FY2025 has $26,186m of
it, of which $24,080m are gains on shares it owns in other companies, and a
three-year share spreads that over every future year. The switch above the chart sets the line to zero, to
see net income without it; it goes into the address (`other=0`) and the
workbook with the sliders.

CVS and UnitedHealth own insurers and book their investment income in
revenue, so operating income already holds it. They get no interest line:
adding one would count the same dollars twice.

Everything else on the balance sheet (goodwill, brands, investments,
leases, deferred taxes, minority interests, other liabilities) is one line,
"other assets less other liabilities", held at its latest amount: equity +
debt - cash - working capital - net PP&E. The balance sheet is shown net:
supplier bills and other operating liabilities are set against the assets
they pay for inside working capital, so the liabilities left are the debt.
Net PP&E is a new line in the concept dictionary,
`PropertyPlantAndEquipmentNet`, or the total with finance lease assets
some companies tag since 2019; 96 of the 100 companies tag it. Where it is
not tagged (ICE), the latest amount stays inside the other line and the
PP&E line shows only what is added after.

**The link to the DCF.** The cash the business makes before paying lenders
and shareholders, unlevered free cash flow, is NOPAT + depreciation - capex
- the increase in working capital - stock pay. With capex built as above,
that is NOPAT - capex beyond depreciation - working capital - stock pay:
the DCF's free cash flow, line for line, and the tests require the two to
be equal exactly, not just close. Interest income and other income are not
operating, and buybacks are financing, so none of the three can touch it or
the value per share. Net income is NOPAT plus the after-tax interest and
other income, so the change in cash is unlevered free cash flow + (interest
income + other income - interest) x (1 - tax rate) + new debt - dividends -
buybacks.

**Buybacks, the share count and earnings per share.** A buyback does three
things: cash falls, equity falls by the same amount, and there are fewer
shares. How many fewer depends on the price paid, so the card needs a price
for each year. It takes the latest close and grows it at the cost of equity
less the dividend, which is the return the DCF says shareholders require: a
consistent assumption, not a forecast. Earnings per share is net income over
the average of the opening and closing count.

Part of every buyback only undoes the shares given to staff. The statements
already charge that stock pay as if it were cash, so the buyback line is the
total less the stock pay, and only that part shrinks the count. Apple in
FY2027: 80.5% of $135,673m of net income is $109,226m; stock pay is $15,375m;
the other $93,851m at $376.02 a share retires 249.6m of 14,532.2m shares.
Earnings per share come out at $9.42, against $8.98 filed for FY2026.

The last per-share line is the DCF value per share at each year end: the
value of the DCF's remaining years, less the debt and plus the cash then on
the balance sheet, over the shares then left. It starts at the DCF card's
value. It shows what a buyback does to those who stay: Apple's DCF value is
$144.73 and the projected price $376.02, so each share retired costs more
than twice what the model says it is worth, and the value per share grows
more slowly than it would have with the cash kept. Bought below value, the
same buyback would raise it.

**What it shows.** For Coca-Cola on the defaults (WORKED_EXAMPLE.md, step
13), FY2026 net income is $12,336m against $13,107m filed for FY2025. Without
interest on cash and other income it would be $8,796m, because $3,890m of
FY2025's income before tax came from interest, bottler profits and other
income. Return on opening equity starts at 38.3% and drifts to 36.8% by
FY2030, and cash climbs from 21.4% of revenue to 43.2%: debt grows with
revenue and 86.8% of profit is paid out in dividends and buybacks, so part of
the cash the business makes still has nowhere to go. The DCF value does not
depend on that, since it values the free cash flow, but the statements show
what the defaults leave idle. Other companies show the opposite: Lowe's and
CSX spend all their cash on buybacks and the card says the buyback was cut,
and Duke Energy's cash turns negative, because it builds more than it earns
and its debt is only allowed to grow with revenue. McDonald's, whose equity
is negative, gets no return on equity until the projected profits make its
opening equity positive.

**Stock pay, counted once.** The operating margin the DCF starts from is
GAAP operating income / revenue, and GAAP operating income is already after
the stock pay expense, so where the reinvestment rate comes from capex and
depreciation (43 of the 55 companies with a full default DCF) the
statements show no separate stock pay line: the cost sits in operating
income, and the shares given to staff dilute the owners instead of using
cash. Turning the switch off adds the expense back as a non-cash item in
operating cash flow and to equity, as a real cash flow statement does,
and the DCF adds the same amount to free cash flow. Where depreciation is
not tagged (the other 11) the reinvestment rate comes from free cash flow
as reported, which already adds stock pay back; there the switch on shows
the cost as cash spent buying back the shares given to staff, which keeps
the share count flat as the DCF's division by today's shares assumes. The
card says which case applies. Until issue 113 the DCF subtracted the
buyback for every company, counting stock pay twice for the first group;
these statements, by showing the operating income the margin comes from,
are where the double count was found.

**What it leaves out.** Acquisitions and other investing are not projected.
Long-term securities (Apple's $80,213m, more than its cash) earn nothing
here, since only cash and short-term investments are counted; where a company
tags the interest on them the rate comes out too high instead (Philip Morris
14.8%, Marriott 10.9%), and the card flags a rate above twice the Treasury
bill's. All buybacks are made at the year-end price. Net income is to all
owners, minority interests included, so earnings per share are slightly high
where those are large. The share count starts from the latest cover page,
which can be up to a year newer than the balance sheet. A projected loss
earns a tax credit at the tax rate, as the DCF's NOPAT does.

**How it is checked.** A toy company is worked by hand for two years in
`tests/test_projection.py`: revenue 1,000 growing 10%, margin 20%, tax 25%,
5% cost of debt on 400 of debt, depreciation 5% of revenue, half of profit
paid out. Year 1: operating income 220, interest 20, net income 150;
depreciation 55, capex 88, working capital 10, dividends 75, new debt 40,
and no stock pay line, as the margin already holds it; cash up 72 to 222;
net assets 222 + 110 + 333 + 350 = 1,015 = debt 440 + equity 575; unlevered
free cash flow 122, the DCF's. With the switch off the 11 of stock pay
(1.0% of revenue) is added back: operating cash flow 206, equity 586. The
same company is worked again with 200 of cash and investments earning 4%,
other income of 1% of revenue and 40% of profit spent on buybacks: net income
164.25, cash 174.425, 97.39 shares left of 100, earnings per share 1.664, and
free cash flow still 122. Apple's FY2027 is worked from its three 10-Ks. Then
all 55 companies with a full default DCF: every projected year balances
(the largest gap is $0.0002, a rounding of the floating point), each year's
cash is last year's plus the cash flow total, and the unlevered free cash
flow equals the DCF's exactly in all 275 company-years. Coca-Cola's FY2026
column is checked figure by figure against WORKED_EXAMPLE.md.

### The model as a spreadsheet you can audit

Analysts hand in and check valuations as spreadsheets. The **Download model
(.xlsx)** button under the DCF sliders writes the DCF you are looking at,
with the sliders where you left them, to an Excel workbook (a bank or
insurer gets its residual income model from the same button on its card).
The point is that the workbook does not contain the app's answers pasted in
as numbers: it contains the calculation.

**What is in it.**

- *Inputs.* One row per input: the eleven slider assumptions, the 10-year
  Treasury yield, the switches (1 = on), the latest 10-K's revenue,
  debt, cash, the other bridge lines and the share count, and the
  projection's rules (depreciation to revenue, payout ratio, interest rate
  on cash, other income to revenue with its switch, buybacks to net income). Each row
  says where the number comes from: whether it is the company default or a
  value you set, the rule and the figures it used, the XBRL tags, and the
  accession numbers of the 10-Ks behind it. Inputs are blue, and each has
  a name (`Growth`, `Margin`, `TaxRate`, `Revenue0`, `Shares`...) that the
  formulas use, so `=Revenue0*(1+Growth)` reads like the formula in this
  document.
- *Projection.* Revenue, NOPAT, capex beyond depreciation, working capital,
  stock pay and free cash flow for years 1 to 5, then the three statements
  and per-share lines of the section above, every cell a formula on the
  Inputs. No cell depends on itself, so iterative calculation stays off.
- *DCF.* Cost of equity, the WACC, each year's discount factor and present
  value, the terminal value, the bridge from enterprise value to equity
  value, and the value per share.
- *Sensitivity.* The 5 x 5 grid of value per share. Each cell is a whole
  DCF in one formula at its row's WACC and its column's terminal growth.
- *Sources.* Every stored filing fact behind the inputs (tag, accession,
  form, filing date, SEC URL), the Treasury yield and the close.

The only typed numbers are on the Inputs sheet (and the year numbers 1 to 5
heading the columns). Change the growth input from 3.69% to 6% and every
other sheet follows; Excel and LibreOffice recalculate when the file opens.
Amounts are stored in dollars and shown in millions.

**Why it is also a test.** A spreadsheet written from the same formulas is a
second, separate implementation of the model: if the Python code and the
workbook disagree, one of them is wrong. `tests/test_workbook.py` runs every
formula of the exported file through the `formulas` package, a Python
program that calculates Excel formulas the way Excel does and shares no
code with this project, and compares the results with the app. For
Coca-Cola at the card's default sliders the workbook has 520 formula cells;
its value per share ($58.35), all 25 grid cells and all 220 projected
numbers equal the app's to the cent (the largest difference is $0.00008, on
lines of billions of dollars, from the order a computer adds decimals in).
Typing 6% into the growth cell gives $65.63, which is what the card shows
with the growth slider at 6.0. JPMorgan's residual income workbook gives
$179.34, and $191.43 with ROE typed as 15%, both the card's. A toy company
is worked by hand in the test: revenue 1,000 growing 10% gives 1,100 in
year 1, NOPAT 1,100 x 20% x 75% = 165, free cash flow 165 - 33 - 10 =
122, the WACC 4% + 1 x 5% = 9%. The test also checks that no cell outside
Inputs holds a typed number, so no result has been pasted in.

**What it does not do.** The rules behind the defaults (a three-year sum,
the median ROE) are worked in Python and typed into Inputs with their
working spelled out, not rebuilt from the filed history with formulas. The
workbook was checked with the `formulas` package, not opened in Excel here.

### The one-page summary

The app spreads one company over many cards: statements, ratios, the DCF,
the football field. When you want to hand one company's picture to someone,
or file it, the **Printable one-page summary** link in the Company view
opens a page at `/summary/<TICKER>` that pulls together the figures an
analyst's tear sheet would show, and prints on one sheet of A4 or Letter.

**What is on it, and where each number comes from.**

- *Business line.* The SIC code and description the company gave the SEC
  (Coca-Cola: 2080, Beverages) and its SIC division (Manufacturing), the
  group its ratios are ranked in.
- *Five fiscal years.* Revenue, gross, operating and net margin, free cash
  flow (operating cash flow less capital expenditure) and the free cash flow
  margin, from the same tables as the Company view. Coca-Cola's FY2025:
  revenue $47,941m, free cash flow $7,408m - $2,112m = $5,296m, which is
  11.0% of revenue.
- *Key ratios.* The latest fiscal year's margins, returns, growth and
  leverage, each with its percentile in the SIC division ("61st of 19":
  above about 61% of the other ranked companies in the division), and the division's
  median beside it, so you can see what "normal" is for the industry.
- *Valuation.* The DCF at the sliders on screen when you followed the link
  (the defaults from the filings if you moved none), with a line under the
  title naming each changed assumption and its default, the low and high of
  the sensitivity grid, the gap to the latest close, and the bear, base and bull
  values, whose growth and margin are the 25th, 50th and 75th percentile of
  the company's own years. A bank or insurer also gets the residual income
  value, because the Company view values it that way.
- *Football field.* The same rows as the DCF card: the DCF across its grid,
  the four peer multiples and the 52-week traded range, each with its range
  written out, against the close.
- *Data age and sources.* The 10-Ks the five years were read from, the
  Treasury yield and its date, and each stored table's retrieval date and
  age in days.

Nothing on the page is typed in or estimated. If a figure is not stored it
prints "not available": JPMorgan, a bank, files no gross profit, operating
income, capital expenditure or long-term debt line, so its margins, free
cash flow and DCF read "not available" while its residual income value
($179.34) and P/E range are printed.

**How it is checked.** Each number on the page is tagged with what it is.
`tests/test_summary.py` fetches the page for Coca-Cola and JPMorgan from the
app, reads every tagged number back from the page, and compares it with the
warehouse tables and the valuation code, to the precision printed. It also
fails if any other digit appears on the page outside a short list of fixed
words, so a number cannot slip onto the page without a check. To prove the
page fits, a script opens all 100 companies' pages in headless Chrome, prints
each to PDF on A4 and on Letter, and counts the pages: one each, in CI on
every push. It does this twice, at the defaults and with every slider and
switch moved, when the line of changed assumptions is longest.

**On paper.** Printing uses the light theme's colours whatever theme you
have on screen (dark backgrounds waste ink and photocopy badly), hides the
buttons, and never splits a card across a page break. The two charts are
drawn as SVG, shapes rather than pixels, so they stay sharp at whatever
resolution the printer uses.

### Sharing a valuation: the sliders in the address

A DCF is only as good as its assumptions, so when you send someone a value
per share they need the assumptions behind it. The app keeps them in the
address bar. Move Coca-Cola's revenue growth to 4%, its operating margin to
30%, the equity risk premium to 5.5% and switch on mid-year discounting, and
the address becomes

    /?ticker=KO&g=0.04&m=0.3&wacc_erp=0.055&mid=1

Anyone who opens it on the same data sees the same $72.77. Reloading keeps it, and the
browser's Back button undoes one move at a time.

**What is written.** One short key per assumption that differs from the
company's default, as a fraction (0.04 is 4%; beta is a plain number). A
slider you did not touch is not written, so a plain `?ticker=KO` always means
"the defaults from the filings".

| Key | Assumption | Key | Assumption |
|---|---|---|---|
| `g` | revenue growth | `tg` | terminal growth |
| `m` | operating margin | `sbc` | stock pay to revenue |
| `tax` | tax rate | `mid` | mid-year discounting (1 on) |
| `reinv` | reinvestment rate | `sbc_cost` | stock pay counted as a cost (0 off) |
| `wc` | working capital to revenue | `synth` | synthetic cost of debt (1 on) |
| `wacc_beta` | beta | `blume` | Blume-adjusted beta (1 on) |
| `wacc_erp` | equity risk premium | `tr` | beta on total returns (1 on) |
| `wacc_kd` | cost of debt | `roe`, `payout` | banks: ROE, payout ratio |
| `wacc_debt` | debt weight | `coe`, `fade` | banks: cost of equity, fade |
| `other` | projection's other income (0 off) | | |

**What is refused.** `g=4` is the easy mistake: 4 means 400%, far outside the
slider's -10% to 25%. The app could quietly use 25%, but then you would read
a value for growth nobody chose. It leaves the key out, uses the default and
says so: "Left out of the address, so the default is used: g=4 (Revenue
growth per year: outside the slider's range, -0.1 to 0.25)". The same goes
for text, a key given twice, a key no assumption has, and a DCF key on a bank.

**The same number in three places.** The printable summary's link and the
workbook button use the same sliders. By hand, the rate behind the $72.77:

    cost of equity = 5.02% + 0.238 x 5.5%                   = 6.33%
    cost of debt after tax = 3.675% x (1 - 17.88%)          = 3.02%
    WACC = 89.77% x 6.33% + 10.23% x 3.02%                  = 5.99%

The summary prints 5.99% and $72.77, and under its title: "Changed from the
defaults: Revenue growth per year 4.00% (default 3.69%); Operating margin
30.00% (default 24.91%); Equity risk premium 5.50% (default 5.00%); Mid-year
discounting on (default off)". The workbook's Inputs sheet has the same line.

**How it is checked.** `tests/test_address.py` sends every slider and switch
of every company the app can value (all 55 with a complete default DCF, and
the finance filers) through the address, one at a time and all together at
random positions, and requires the same sliders and the same value to the
cent back. It compares the Company view, the summary and the recalculated
workbook at moved sliders, and tries fourteen unusable values. The browser
walk of section 10 presses the arrow keys, then Back and Forward.

**What it does not do.** The address holds the sliders, not the data. Opened
on a newer copy of the filings and prices, the sliders it does not name
start from the new defaults, and the value moves with them.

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
(the stored Treasury files go back to 2017 for this), and the share count is
the one on the 10-K's own cover page. Beta uses only the monthly closes
stored up to the filing date, and the debt weight the close on the filing
date. Then the same DCF code as the card runs with every default.

The stored prices start in December 2016, so every filing date has a close
and the debt weight always uses the market value of equity. Beta needs the
60 monthly returns before the filing: a 10-K filed from 13 December 2021 on
has them (61 month-end closes from December 2016), an earlier one does not
and gets beta 1 with the number of returns it had, as does a later one of a
company that listed after 2016 (Uber, Constellation Energy).

**Which cases.** Stored daily prices run from December 2016 to December
2026. A 10-K counts when there is a closing price within a week before the
date two years after filing, so filings from 2016 to December 2024 qualify:
797 company-years. 441 are skipped, each with its reason, most because the
filings lack a line the default DCF needs (175 have no operating income or
revenue line, which banks and some others do not tag; 112, 88 of them 10-Ks
for fiscal 2016, lack the previous year's revenue the growth default needs,
as the facts kept start with fiscal 2016; 78 lack a line for the
reinvestment rate; 51 a short-term debt or cash line for working capital;
25 a debt line for the cost of debt or the debt weight). That leaves 356
cases from 59 companies, filed from March 2017 to December 2024. Alphabet,
Visa, Mastercard, Comcast, UPS and AppLovin are among them because their
cover-page count is now the sum of their share classes, each read from that
10-K's own instance (section 4). Under the double count
(section 8) 16 more were skipped only because the filings by then tagged no
stock-based compensation (Philip Morris, Southern Copper, Southern and
Verizon); their margins already hold the expense, so they are cases again. Where a company split its shares after a
cover-page date (Walmart 3-for-1 in 2024, Nvidia 10-for-1, Amazon 20-for-1
and 12 more companies), the stored prices are adjusted for it, so that share
count is multiplied by the split ratio.

**Two measures.**

1. *Gap*: DCF value per share / price two years later - 1. Minus 36% means
   the DCF was 36% below the later price.
2. *Market-implied terminal growth*: keep everything else as it was and ask
   which terminal growth rate would have made the DCF equal the later price.
   If that rate lies between the lowest and highest terminal growth in the
   sensitivity grid (the default 2.5% minus or plus 1 point, so 1.5% to
   3.5%), the grid "contained" the later price on the growth axis.

**Worked example: Apple's FY2022 10-K, filed 28 October 2022.** The 10-year
yield that day was 4.02%. The defaults from the filings then: revenue growth
14.87% a year ((394,328 / 260,174)^(1/3) - 1, FY2019 to FY2022, in $m),
operating margin 28.48%, tax rate 16.20%, reinvestment 0% (Apple's capex was
below depreciation), working capital -1.64% of revenue. The WACC as known
that day: beta 1.23, the slope of Apple's 60 monthly returns on SPY's from
November 2017 to October 2022 (covariance 0.003530 / variance 0.002864), so a
cost of equity of 4.02% + 1.23 x 5% = 10.18%; cost of debt $2,931m interest /
average debt $122,394m = 2.39%, or 2.01% after 16.20% tax; debt weight
$120,069m / ($120,069m + 15,908m shares x $155.74 close = $2,477,530m) =
4.62%; WACC = 95.38% x 10.18% + 4.62% x 2.01% = 9.80%. Stock-based
compensation as known that day: (6,829 + 7,906 + 9,038) / 1,034,660 = 2.30%
of revenue over FY2020 to FY2022, already inside the operating margin (Apple
tagged depreciation), so no separate line. With debt $120,069m
and cash $23,646m plus current marketable securities $24,658m (the bridge,
section 8), the DCF gave $133.91 per share ($147.19 with stock pay added
back, $150.95 before the WACC; $120.63 under the double count). Apple closed
at $233.40 on 28 October 2024: a gap of -42.6% (-36.9% with stock pay added
back, -35.3% before the WACC). With
only five years of prices stored (and debt and cash as the whole bridge),
this case had beta 1, a WACC of 8.70% and $158.47 (-32.1%): the regressed
beta moved it further from the later price.

For the implied growth: at $233.40 the shares are worth $3,712,955m. Add debt,
subtract cash and marketable securities and subtract the $544,593m that years
1 to 5 are worth today, then undo five years of discounting (divide by
0.6265): the price needs a terminal value of $5,171,887m at the end of year
5. The year-6 cash flow is the year-5 cash flow before working capital, NOPAT
of $188,197m (nothing reinvested, stock pay inside the margin), times
(1 + g), less working capital of -1.64% x year-5 revenue of $788,583m
($-12,965m) times g; the terminal value is that over (9.80% - g). Solving
for g:

    g = (5,171,887 x 0.0980 - 188,197) / (5,171,887 + 188,197 + 12,965) = 5.93%

5.93% is above the grid's 3.5% (6.35% under the double count), so this case
is outside the grid, and even the grid's most generous cell (8.80% and 3.5%)
stays below the price.

**What came out** (from `python -m equity_desk.bench`; `python -m equity_desk.backtest`
prints all 356 cases and every skipped one), with the same cases before the
WACC (Treasury + 5%, no debt, no working capital, stock pay still counted
once) for comparison:

| Filed in | Cases | 10-year yield | WACC | Median gap, either way | Before the WACC | Implied growth inside the grid |
|---|---|---|---|---|---|---|
| 2017 | 13 | 2.05% to 2.46% | 6.19% to 7.30% | 44.3% | 53.7% | 4 |
| 2018 | 41 | 2.72% to 3.20% | 5.27% to 7.86% | 43.0% | 48.6% | 9 |
| 2019 | 47 | 1.57% to 2.76% | 5.45% to 7.71% | 45.2% | 47.4% | 8 |
| 2020 | 48 | 0.55% to 1.70% | 4.65% to 6.64% | 47.9% | 49.3% | 18 |
| 2021 | 49 | 1.07% to 1.74% | 5.01% to 7.03% | 51.1% | 44.6% | 15 |
| 2022 | 53 | 1.78% to 4.02% | 3.53% to 11.96% | 68.6% | 53.2% | 11 |
| 2023 | 51 | 3.39% to 4.78% | 4.55% to 13.87% | 62.4% | 60.2% | 10 |
| 2024 | 54 | 3.73% to 4.52% | 4.98% to 15.80% | 49.9% | 65.6% | 15 |
| All | 356 | | | 50.8% | 53.0% | 90 (25%) |

**Before and after the ten years of prices.** With five years stored (closes
from December 2021) the backtest had 217 cases, all filed from December
2019. None had 60 monthly returns before it, so every beta was 1, and the 78
filed before the first close used book weights. The WACC then made the
median gap worse, 55.9% to 64.6%, and the book weights were to blame: many
large companies buy back shares, which lowers book equity far below market
value (Apple's FY2021 book equity was half its debt), so book weights gave
debt up to 90% of the money, the WACC fell as low as 2.83%, close to the
2.5% terminal growth, and the terminal value ballooned (Apple's FY2021 DCF
was $791.49 against $168.22 two years later). Those 78 filings had a median
gap of 88.4% against 47.1% before the WACC.

Now every case uses market weights and the WACC narrows the median gap,
53.0% to 50.8%. The split by beta:

| Beta | Cases | Filed | Beta range (median) | Median gap | Before the WACC | Inside the grid |
|---|---|---|---|---|---|---|
| Regressed on the 60 monthly returns before the filing | 152 | 2021-12-13 to 2024-12-20 | 0.35 to 2.36 (0.97) | 57.9% | 58.3% | 36 |
| 1, fewer than 60 returns stored before the filing | 204 | 2017-03-23 to 2024-02-27 | 1 | 50.1% | 48.1% | 54 |

So the improvement comes mostly from the market weights, not the betas: on
the cases with a regressed beta the WACC moves the median gap only a little
from where Treasury + 5% had it (57.9% against 58.3%), and for single
companies it can go either way (Apple FY2022 above moved from -35.3% to
-42.6%). A beta
measured on five past years says how a share moved with the market then; it
does not make a two-year-later price easier to hit.

The default DCF was below the later price in 236 of 356 cases (270 before
the WACC). For the 2022 to 2024 filings the regressed betas spread the WACC
from 3.5% to 15.8%, and the later prices were mostly higher: the market was
discounting these companies at a lower rate, or expecting more growth than
the last three years showed, than the defaults assume. The market-implied
terminal growth lies inside the grid's 1.5% to 3.5% in 90 of 356 cases
(25%), and the later price lies somewhere among the grid's 25 values in 178.

**Stock pay in the backtest.** Stock pay is counted once, as on the card:
inside the operating margin for 281 of the 356 cases, a separate line for
the 75 whose filings then tagged no depreciation. Each case that tags stock
pay (340) also keeps the value with it added back (the switch off) on the
same inputs. The median stock pay is 0.99% of revenue; adding it back
narrows the median gap on those cases to 47.2% and leaves the DCF below the
later price in 222 of 340. Before the share classes were summed, under the
double count the backtest had 302 cases and a median gap of 53.5% (214 below
the later price); before stock pay was counted at all, 318 cases and 50.3%.
A smaller gap is not a reason to leave
stock pay out: the gap measures how far the defaults sat from a later
price, which these defaults mostly undershoot, and adding back a real cost
moves any undershooting value up.

**How to read it.** 356 cases from 59 large companies that are still large
today, with two-year windows that overlap, is a bigger sample than 20 but
still not an independent one: it describes how these defaults behaved on
these companies from 2017 to 2026, not how a DCF does in general. A gap is not a forecast error in the strict sense
either, because a DCF value is what the company is worth on the filing date,
not a price forecast for two years later. The point is that the defaults are
a starting point that needs the sliders, and the backtest shows by how much
and in which direction.

**With the dividends.** A DCF values the cash the company will hand its
owners, dividends included, so comparing it with the later price alone
leaves out what an owner was paid in between. Each case therefore also
compares the value with the later price plus the cash dividends per share
that went ex after the filing date and up to the later close (section 5),
not reinvested:

    gap with dividends = DCF value / (later price + dividends received) - 1

Coca-Cola's fiscal 2023 10-K, filed on 20 February 2024: the default DCF gave
$72.10 against $79.84 two years later, a gap of -9.7%. In those two years
eight dividends went ex, four of $0.485 and four of $0.51, $3.98 in all, so
the owner had $79.84 + $3.98 = $83.82, and the gap is 72.10 / 83.82 - 1 =
-14.0%. Over all 356 cases the median absolute gap is 50.8% against the price
alone and 50.6% against price plus dividends; on the 306 cases that received
a dividend, 48.0% and 46.0%, the dividends a median 3.7% of the later price.
Most defaults sit below the later price (236 of 356), and adding the dividends
puts the bar higher still (244 below), so for those the gap widens; for the
values above the price it narrows. The total is about the same, but the
comparison is now with what an owner actually had.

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
price changes. A change is simply "new price divided by old price, minus one":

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
**-25.19%**.

Beside the 1-month and 1-year price changes the table shows the **total
return** over the same dates (section 5): the dividends that went ex in
between, each reinvested at its ex-date close. Coca-Cola over the year to 21
December 2026: the close went from $70.06 to $92.78, a price change of
+32.43%. Four dividends of $0.53 went ex, at closes of $77.34, $80.91, $88.71
and $93.98, so the total return is 1.32429 x (1 + 0.53 / 77.34) x (1 + 0.53 /
80.91) x (1 + 0.53 / 88.71) x (1 + 0.53 / 93.98) - 1 = **+35.77%**. For
Bitcoin, or a stock that paid nothing, the two columns are the same. Hover a
total to see how much was paid.
A month back from 31 March is the last day of February, since there is no
31 February. When the stored history does not go back far enough, the cell
says "not available".

The small line next to the changes (a **sparkline**) is the past year of
closes. It is green when the price is higher than a year ago and red when it
is lower; the signed number beside it says the same in words, so the colour
is never the only clue. Hover a change to see the old price it was compared
with, or the sparkline to see a date and price.

### The risk card: how bumpy, how deep, how alike

Under the table, the **Risk** card answers three questions an analyst asks
first about a basket: how much do the prices jump around, how far have they
fallen from a high, and do they move together? Every figure describes past
prices only. None of them says what will happen next, and none is a reason
to buy or sell.

All of it is computed in SQL (`risk.py`) from the stored daily closes with
the dividends reinvested (the total return index of section 5), over a
**window**: the last year by default, three years or everything stored. The
window ends at the latest close of any symbol in the list.

**Daily return.** Each day's move is measured as a *log return*: the natural
log of today's index over the previous one, ln(I_today / I_before). For a
small move it is almost the same as the percentage change (ln(1.01) = 0.00995
against 1%), and log returns add up over days, which makes the maths below
simple.

**Volatility** is how widely those daily returns spread: their standard
deviation (the typical distance from the average day). One day's spread is
turned into a yearly figure by multiplying by the square root of the number
of returns in a year, because if the days are independent their variances
add up. A US stock or ETF trades about 252 days a year, so it is x sqrt(252)
= x 15.87; crypto trades every day, so it is x sqrt(365) = x 19.10. Over the
year to 23 December 2026 Coca-Cola's volatility was 19.0% and Bitcoin's
49.3%: Bitcoin's daily moves were about two and a half times as wide.

A ten-day example, the one `tests/test_watchlist_risk.py` works by hand:
nine daily log returns of 0.02, -0.01, 0.03, -0.05, 0.01, 0.02, 0.03, -0.01
and 0.02. Their average is 0.06 / 9 = 0.00667. The squared distances from
the average add up to 0.0058 - 9 x 0.00667^2 = 0.0054; divided by 9 - 1 = 8
that is 0.000675, whose square root, 0.02598, is the daily volatility. A
year: 0.02598 x 15.87 = **41.2%**.

**Maximum drawdown** is the worst fall from a previous high. Walking through
the window day by day, the database keeps the highest index so far (a
*running maximum*, `MAX(...) OVER (ORDER BY date ROWS BETWEEN UNBOUNDED
PRECEDING AND CURRENT ROW)`), and each day's drawdown is index / running
high - 1. The worst of these is the maximum drawdown. The card names three
dates: the **peak** (the high the fall started from), the **trough** (the
lowest point) and the **recovery** (the first later day back at the peak,
or "not yet"). In the ten-day example the running total of the returns is
0, 0.02, 0.01, 0.04, -0.01, ...; the high of 0.04 on day 4 is followed by
-0.01 on day 5, a gap of 0.05, so the drawdown is e^-0.05 - 1 = **-4.88%**,
and day 8 (0.05) is the first back above the high. Coca-Cola's worst stretch
in the last year was -7.9%, from 27 February to 22 April 2026, recovered on
18 May. The chart under the heatmap draws the chosen symbol's index and its
drawdown with that stretch shaded.

**Beta to SPY** is how much a symbol moved, on average, when SPY (the S&P 500
fund) moved by 1%: the slope of the best straight line through its daily
returns plotted against SPY's, over the last year whatever window is picked.
JPMorgan's was 0.78; Coca-Cola's was -0.19, so over that year it tended, if
anything, to move against the market. (The DCF card's beta in section 8 uses
five years of monthly returns instead; the two answer different questions.)

**Correlation** runs from -1 (always moving opposite ways) through 0 (no
relation) to +1 (always the same way). Two series are lined up on the days
both have a price, and each return runs from the previous shared day. That
matters for crypto against a stock: Bitcoin has prices on Saturday and
Sunday, the stock does not, so for the pair Bitcoin's Monday return is
measured from Friday's close, the same stretch as the stock's. In the
ten-day example lining up the weekend properly gives a correlation of
0.965; pairing Monday's one-day crypto move with the stock's three-day move
would give 0.951. In the last year SPY and QQQ were at 0.94 over 249 shared
days, Bitcoin and Ether at 0.90 over 363, and Coca-Cola and SPY at -0.16.
The heatmap colours each pair from red (-1) through grey (0) to blue (+1),
prints the number in each cell in black or white (whichever stands out more,
always at a contrast ratio of at least 4.5 to 1), and the table beside it lists
every pair with its count of shared days.

**Not available.** A standard deviation from a handful of days says very
little, so each figure needs at least 60 daily returns (about three months
of trading); a pair needs 60 shared days. A symbol or pair with fewer reads
"not available" with the count and dates, never a number.

The **light theme** switch in the top bar changes the whole page: the page
colours and the charts change together. The browser remembers the choice, so
the app opens in the same theme next time. Until the switch has been used,
the app follows the computer: if the operating system is set to light mode,
the first page is light, and dark otherwise (browsers pass this setting on
as `prefers-color-scheme`). The choice is made by a few lines in the head of
the page, before any colour is drawn, so a reader on a light system never
sees a dark page flash first. Once you use the switch, your choice wins over
the system setting on every later visit.

Both themes come from one file, `src/equity_desk/assets/tokens.css`, which
lists each colour once per theme under a name that says what it is for:
the page background ("surface"), cards ("raised"), text, muted text, links
("accent"), up and down moves ("positive", "negative") and "not available".
The page reads those names, and the charts are drawn from the same file, so
the chart background is exactly the page background and a rising candle is
the same green as a rising watchlist change. Text has to stay readable: the
tests compute each text colour's contrast with its background by the WCAG
formula (21:1 is black on white, 1:1 is no difference) and require at least
4.5:1, the usual minimum for body text; the weakest pair is 5.03:1 (the
light theme's green on a card). The app also works on a phone: columns
stack, wide tables scroll sideways with the row names held in place, and if
your device asks for reduced motion the small fades and slides are switched
off. `python scripts/capture_views.py` opens every tab at 375, 768 and 1280
px wide and measures the page: in the run that made the README pictures no
tab was wider than its screen.

### Bitcoin and ether: how many coins there are, and how many may still come

Click BTCUSDT or ETHUSDT in a watchlist, or type "bitcoin" in the top bar, and
the **Crypto** tab opens with the same price chart as a stock has. A coin has no
revenue and no filings, so most of this project does not apply to it. One
question from company analysis does: **how much of it is there, and how much more
can be issued?** For a company that is the share count and the dilution from
new shares.

Three counts answer it:

| Count | What it is | Nearest thing at a company |
|---|---|---|
| Circulating supply | coins issued and free to trade | shares outstanding held by the public |
| Total supply | coins issued so far, less those destroyed | shares issued, less those retired |
| Maximum supply | the most coins the rules ever allow | authorised shares, if the limit could not be raised |

Bitcoin's rules stop at 21 million coins. New ones are paid to those who keep the
network running, and that payment halves about every four years. Ether's rules
set no limit, so "how much is still to come" has no answer, and the tab says
"not available" with that reason instead of guessing.

A worked example with **made-up round numbers** (the project's tests use the same
ones; they are not market data): a coin costs $50,000, 20,000,000 are in
circulation, all that were issued, and the maximum is 21,000,000.

- **Market value** = price x circulating supply = 50,000 x 20,000,000 =
  $1,000 billion. It is what market capitalisation is for a company.
- **Fully diluted value** = price x maximum supply = 50,000 x 21,000,000 =
  $1,050 billion: the market value if every coin existed and the price stayed
  the same. The second half of that sentence is the weak part. Nobody promises
  that the price holds while coins are added, so it is a way to compare coins,
  not a forecast.
- **Share of the maximum already issued** = total supply / maximum supply =
  20 / 21 = **95.2%**.
- **Dilution still to come** = maximum / circulating - 1 = 21 / 20 - 1 =
  **5.0%**. If the whole market value stayed at $1,000 billion, each coin would
  be worth 1,000 billion / 21,000,000 = $47,619, which is 4.8% less. (5% more
  coins make each worth 1 / 1.05 of before, so the fall is a little less than 5%.)
- **30-day volume over market value**: $10 billion traded on each of the last 30
  days is $300 billion, and 300 / 1,000 = **30%**. A higher share means that more
  of the coin changes hands. Reported volume counts some trades a firm makes
  with itself, so read it as a rough guide.

CoinGecko also sends a "fully diluted valuation", but works it out on the *total*
supply even where there is a maximum, which leaves out the coins to come. The tab
therefore computes its own from the maximum, and compares only the market value
with the one CoinGecko sends.

**Two sources for one price.** Binance is one exchange; CoinGecko averages many.
The tab sets the two prices of the same day side by side: gap = Binance close /
CoinGecko price - 1. With a close of 49,950 against 50,000 the gap is 49,950 /
50,000 - 1 = **-0.1%**. Two details matter:

- *The same moment.* Binance's close for 20 December is the last price before
  midnight UTC. CoinGecko stamps its daily price 00:00 on the 21st, which is the
  same midnight. Matching the two on the printed date would compare prices a full
  day apart, and a normal daily move would look like a disagreement.
- *The same money.* Binance quotes in USDT, a token meant to be worth one dollar;
  CoinGecko quotes in dollars. If USDT trades at $0.999, a small gap is right.

**Why the figures may be missing.** CoinGecko does not allow its data to be passed
on, so this project's files have none. The tab then shows the chart and four
steps to fetch the figures with a free key of your own. They stay on your
computer; docs/DATA.md gives the terms.

### Reading the Company view on a phone or a half screen

The Company view has grown to more than a dozen cards, and on a phone that is
a very long page. Three things keep it readable at any width.

**A menu of sections.** A bar of links (Statements, Price, DuPont, Quality,
Trends, Valuation history, Peers, DCF, Projection, or Residual income for a
bank or insurer) stays at the top of the screen while you scroll. Pressing one
takes you to that card, and the keyboard focus goes with it, so pressing Tab
next continues inside the card instead of back at the top. The link of the
card you are reading is underlined, and on a phone the bar slides sideways to
keep that link in view. If your device asks for reduced motion, the page jumps
instead of scrolling smoothly.

**Cards that rearrange.** The layout changes at three widths, written once in
`tokens.css`: below 768 px (a phone) everything is one column; from 992 px the
statements sit beside the price chart; from 1200 px the smaller cards (DuPont,
quality, valuation history, peers) pair up two to a row, while the Trends and
DCF cards keep the whole width because their charts need it. A table that is
wider than its card, such as ten years of an income statement, scrolls sideways
inside the card with the line names held on the left, so the page itself never
scrolls sideways.

**Charts that fit their card.** A chart is drawn at the width of its card, and
redrawn when the card gets narrower or wider (turning a phone on its side, or
dragging a laptop window to half the screen). On a phone, a legend that would
take half the width beside the chart moves under it, and the axes show fewer
numbers so they do not run into each other. The DCF sliders get a larger track
and handle, sized for a finger.

How this is checked: `python scripts/layout_check.py` opens Coca-Cola,
JPMorgan and Berkshire Hathaway at 375, 768 and 1280 px in both themes and
fails if anything runs past the side of the page, if a chart is wider than its
card, if any text is smaller than 12 px, or if a menu link does not move the
focus to its card. In the committed run that was 18 pages and 19,744 pieces of
text with no fault.

### Finding a company from the top bar

Picking one of 100 companies from a long drop-down on the Company tab was the
slowest step in the app, and the browser's Back button did not undo it. The
top bar now has a **search box** on every tab. Press `/` anywhere (outside a
text box) and the cursor jumps into it; type a ticker, part of a name or a
line of business, and up to eight matches appear, each with its ticker,
name, SEC industry division and latest stored close. The up and down arrows
move through the list, Enter opens the highlighted company (or the first one)
in the Company view, and Escape closes the list. Nothing is fetched from the
internet: the 100 companies are searched in memory.

The order of the list follows a simple score, from best to worst:

| Score | When | Example |
|---|---|---|
| 1000 | what you typed is the ticker | `ko` finds Coca-Cola (KO) |
| 900, less 1 per extra letter | the ticker starts with it | `ma` finds Marriott (MAR) at 899 |
| 700 | the company name starts with it | `coca` finds COCA COLA CO |
| 600 | every word typed starts a word of the name | `new york` finds Bank of New York Mellon |
| 300 | every word typed starts a word of the SEC business line | `bank` finds the "National Commercial Banks" |

Capital letters and punctuation are ignored (`coca-cola` and `at&t` work, and
`brk.b` is Berkshire's BRK-B), and the state codes the SEC adds to some names
("AMERICAN TOWER CORP /MA/") do not count as words. Equal scores are listed
by ticker. So `well` lists Welltower first, because WELL is its ticker, and
then Wells Fargo, whose name only starts with it; `bank` lists Bank of
America and Bank of New York Mellon (their names start with "bank") before
Citigroup, Capital One, JPMorgan and Wells Fargo (their SEC business line is
"National Commercial Banks"). When nothing matches, the box says so and
suggests what to try instead of showing an empty list.

The company you open is written into the page address (`/?ticker=JPM`), so
the page can be bookmarked or shared, and the browser's Back button returns
to the company you were looking at before. The two crypto pairs can be
found the same way (`bitcoin`, `eth`, `crypto`) and open the Crypto tab at an
address of their own (`/?crypto=BTCUSDT`). A screen reader hears the box
named "Find a company by ticker, name or business line", is told whether the
list is open and which entry is highlighted, and hears the count ("6
companies match bank") as the list changes.

### Using the app without a mouse or without sight

A chart is a picture: someone using a screen reader (software that reads the
page aloud) hears nothing useful from it, and an analyst often wants the
numbers behind it anyway. So under every chart there is a **Show data**
switch. Opened, it shows a table of exactly what the chart draws: for the
price chart one row per trading day with the open, high, low and close and
each indicator; for the trend charts one row per year with the XBRL tag and
accession number of each figure; for the football field, the tornado, the
waterfalls and the bridge one row per bar with where it starts and how long it is; for the 3D
view the full grid of values. The column headers give the units (US$ per
share, US$ millions, percent) and a line under the table says where the
numbers come from. The table is not typed separately: it is read off the same
chart data the browser draws, and a test reads every table back and checks
each value against the chart, value for value (2,510 trading days x 12 values
for Apple's price chart, for example). A missing figure reads "not available"
in the table, as it does everywhere else.

The rest of the page works from the keyboard. The first press of Tab shows a
**Skip to main content** link that jumps past the top bar; Tab then moves
through the page in the order it is laid out, and the left and right arrow
keys move between the tabs. Whatever has focus is drawn with a 2 px ring in
its own colour (amber in the dark theme, burnt orange in the light one), at
least 3:1 against the background as the accessibility guidelines ask for
non-text marks; the weakest pair is 5.05:1 (the light ring on a card). Every
slider, filter box and drop-down has a name a screen reader reads out
("Revenue growth per year, percent"), and when an arrow key moves a DCF
slider, the line above the result ("DCF value $58.35 per share at a WACC of
5.88%, -37.1% from the close ...") is read out again with the new value.

How this is checked: `python scripts/a11y_check.py` opens the app in the same
headless Chrome the screenshots use and runs **axe-core**, a widely used
open-source accessibility checker, on all nine tabs in both themes, with
every data table open; it fails on any problem axe rates "serious" or
"critical". It also lists the Tab stops at 375, 768 and 1280 px and checks
they follow the layout, and it presses Tab and the arrow keys the way a
keyboard user would through the DCF sliders (ten then, eleven since the
stock-based compensation slider), checking after each arrow press that the
spoken value changed and that the waterfall drew a bar for that slider. That walk found a real
fault: tabbing through a small number box beside each slider quietly rounded
its value (Coca-Cola's revenue growth went from 3.689% to 3.5%, which
changed the DCF), so the box was removed. A second walk checks the sliders'
address (section 8): two moves, Back, Back, Forward and a reload. It found a fault
too: the address is written a moment after the last move, and a reader who had
opened another tab by then was pulled back to the Company tab. The walk once
blamed the app for its own haste, too. It moved a slider back, waited a fixed
0.4 seconds and went on to the stock pay slider, which must leave Coca-Cola's
value alone. On a slow machine the answer to the move before arrived only
then, the value changed, and the stock pay slider was blamed. The script now
counts the requests the page has open and reads a value only once all of them
are answered and none has started for 0.6 seconds, like waiting for a
calculator to finish before pressing the next key. What this does not prove: no person
has used the app with a real screen reader, and an automatic checker catches
only part of what makes a page hard to use.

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
without fetching anything.

**Exhibit 13.** Four companies (Wells Fargo, BNY, Progressive and IBM) answer
"Item 7. Management's discussion" in their 10-K with a pointer to their
annual report, which they file with the 10-K as Exhibit 13. For each latest
10-K the app reads the filing's index page at the SEC, which lists every
document of the filing with its type, and when one is of type EX-13 it
stores that document too, as one section called "Exhibit 13 (Annual
Report)" with the same accession number (4 documents, 3,003 passages; the
library then holds 100,206). A search result or an Ask answer from it is
cited as, for example, "10-K 0000072971-26-000133, Exhibit 13 (Annual
Report)", and the Library's section filter has an entry for it. The ten filings of the five hand-checked companies
are also copied to `data/extract/filings/` for quick tests.

Do not confuse these 200 filings with the 2,839 filing *records* in the
warehouse: the date, form and accession number of each 10-K and 10-Q in the
companies' SEC filing lists, which the Library tab lists with their links.
Only the latest 10-K and 10-Q of each company have their text stored.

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

A search over the five companies takes a median 0.72 ms; over all 100,206
passages of the 100 companies (the four Exhibit 13 documents included) a median 17 ms, after a one-off index build of about 8 seconds when the app
starts.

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
   filing passages of section 11 are ranked, in a way of their own described
   below. A passage is kept only if it contains at least half of the
   question's own words (leaving out small words and the company's name; a
   rare word counts for more than a common one) and any year the question
   names. When no company is named the bar is three quarters. Each item gets a label: F1, F2 ... for figures, P1, P2 ...
   for passages.
4. *Write the answer.* Without a model, each figure becomes one sentence from
   a fixed template, and from each passage the one sentence that holds most
   of the question's words is quoted word for word. A question that starts
   "how many", or asks what was paid, gets a sentence with a figure in it. With a local model (Ollama, see the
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
| Passage (cites a passage in the labelled filing and section) | 6 of 10 |
| Advice or forecast (refused) | 10 of 10 |
| Not answerable (says "Not in the stored data") | 8 of 8 |

All 22 answers given pass the source check. Of the four passage misses, two
are new with the ranking described next: Microsoft's price for Activision
Blizzard and Apple on the Section 232 tariffs were found before. The other two
quote a real sentence of the right company that does not answer the question.

**How passages are ranked for a question (BM25).** The Library search of
section 11 compares whole passages with a query. A question is different: a
few words matter, and it should not matter whether the filing writes "employ",
"employed" or "employees". BM25 is the standard formula for this. For every
word of the question that a passage contains, the passage earns

    rarity x tf x 2.2 / (tf + K)

where tf is how often the word occurs in the passage and K is
1.2 x (0.25 + 0.75 x passage length / average length). Two things follow. A
second mention adds less than the first, and a mention in a long passage is
worth less than one in a short passage. Rarity is ln(1 + (N - n + 0.5) /
(n + 0.5)) for a word found in n of N passages.

A worked example, checked in `tests/test_search.py`: three passages, and the
question "fuel employees".

| Passage | Words that count | Length | K |
|---|---|---|---|
| A: "Employees joined unions." | employ, join, union | 3 | 1.2 x (0.25 + 0.75 x 3/4) = 0.975 |
| B: "Employees and employees, unions strike over pay rises." | employ twice, union, strike, pay, rise | 6 | 1.2 x (0.25 + 0.75 x 6/4) = 1.650 |
| C: "Fuel prices rose." | fuel, price, rose | 3 | 0.975 |

"Employ" is in 2 of 3 passages: rarity ln(1 + 1.5/2.5) = 0.470. "Fuel" is in 1:
ln(1 + 2.5/1.5) = 0.981. So:

- A scores 0.470 x 1 x 2.2 / 1.975 = 0.524
- B scores 0.470 x 2 x 2.2 / 3.650 = 0.567
- C scores 0.981 x 1 x 2.2 / 1.975 = 1.093

C is first because it has the rare word. B says "employees" twice but is twice
as long, so it is only just ahead of A.

Two rules are added. The **section boost** multiplies a passage's score by 1.5
when it stands where companies put the answer: Item 1 for employees, Item 1A
for risks, Item 7 for borrowing, Item 2 for headquarters. For employees it also
searches for the filings' own words, "employed full-time", because "How many
people work for Amazon?" shares no word with "we employed approximately
1,576,000 full-time and part-time employees". The **figure rule** is the one in
step 4.

**How the ranking was chosen without fooling ourselves.** Ten questions are too
few: getting 6 instead of 5 right can be luck. So 60 new questions were written
about 30 other companies, each labelled by reading the 10-K: which filing, which
section, which words the right passage contains. They were split by company into
two halves of 30. One half, the *development* half, was used to try things. The
other was *held back*, like an exam paper kept in an envelope. If you practise
on the exam itself, a good mark proves nothing.

| Ranking, development half | Right | Quoted | Unanswerable left unanswered |
|---|---|---|---|
| TF-IDF cosine (the old ranking) | 7 of 30 | 4 | 10 of 10 |
| TF-IDF + section boost | 13 of 30 | 11 | 10 of 10 |
| TF-IDF + neighbouring passages merged | 8 of 30 | 7 | 10 of 10 |
| BM25 | 17 of 30 | 14 | 10 of 10 |
| BM25 + neighbouring passages merged | 14 of 30 | 12 | 9 of 10 |
| BM25 + section boost | 19 of 30 | 17 | 10 of 10 |
| BM25 + section boost + figure rule (chosen) | 21 of 30 | 18 | 10 of 10 |
| All of these together | 15 of 30 | 14 | 9 of 10 |

"Right" means the answer cites a passage of the labelled filing and section
with the expected words; "quoted" that the quoted sentence itself has them.
`python -m equity_desk.passage_benchmark` prints all 16.

On the development half 16 rankings were compared. The old one got 7 of 30,
plain BM25 17, BM25 with the section boost 19, and with the figure rule as well
21. Scoring a passage together with its neighbours, which sounded sensible,
lowered BM25 to 14 and was dropped. The choice was committed, and then the
envelope was opened: the old ranking got 10 of 30 and the new one 19. It gained
ten questions and lost one. If the two were equally good, a split of eleven
questions as uneven as that would turn up about 1.2% of the time (the sign
test: 2 x (11 + 1) / 2^11 = 0.0117), so luck is an unlikely explanation. On the
ten original questions it gained three and lost two, which on its own would
prove nothing.

A ranking could also look good by answering everything, so each half has ten
more questions the filings cannot answer ("How many golf courses does Waste
Management run?"). All 20 still get "Not in the stored data." One development
question that used to get a wrong passage, on Alphabet's leases that have not
started, now gets that reply too.

Eleven of the 30 held-back questions are still answered wrongly, for example how
many stores Home Depot runs. And the envelope can be opened only once: the next
change to the ranking needs new questions.

**What it cannot do.** The model mode was not measured: no model was
installed on the machine these numbers come from, and the tests use a
stand-in that returns fixed text. The check guards numbers and quotations,
not meaning: a sentence that cites the right figure but describes it wrongly
("revenue fell to $391,035m" when it rose) passes. The word lists know the
28 statement lines and 15 ratios; a question about anything else, such as a
segment's sales, goes to the passage search.

## 13. How we know the numbers are right

- **Hand-checked tests.** For all five fixture companies, FY2024 gross margin,
  ROE and free cash flow were worked out by hand from the 10-K and written into
  the test file with the arithmetic, and so were the derived figures in the
  table above. The tests fail if the database disagrees.
- **Full reconciliation.** The benchmark recomputes every ratio for every year
  of all 100 companies (15,984 values) a second time with separate code and
  compares the two. All 15,984 agree, including the 5,649 that are "not
  available" in both. The same is done for the trailing twelve-month figures
  and ratios, growth included, at every quarter end: 34,455 of 34,455 agree,
  10,670 of them "not available" in both because a quarter is missing.
- **TTM tests.** Apple's TTM revenue, free cash flow and ROE are worked out by
  hand from four 10-Q and 10-K figures, Coca-Cola's TTM growth from eight
  quarters and Duke's TTM through its 10-Q XBRL files (section 3). A test removes one of
  Apple's 10-Qs from a copy of the data and checks that every TTM figure whose
  window needs that quarter reads "not available" in the Company view and the
  screener while the fiscal years stay as they were.
- **Coverage report.** For each company's latest year the benchmark counts how
  many of the 25 core concepts were found: 83.3% overall, 92.3% for
  manufacturers and 68.2% for banks, insurers and property companies, whose
  statements simply have no gross profit, R&D or current assets lines. The two
  bank lines are counted apart (net interest income for 12 companies, the
  provision for credit losses for 16, loans for 14). The list of missing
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
  10, and the tests compare them with the app. The risk card's volatility,
  drawdown dates, correlation and beta are worked by hand on a ten-day toy
  series, and the SQL is checked against numpy on Coca-Cola, SPY and
  Bitcoin, with numpy rebuilding the total return index from the stored
  closes and dividends itself.
- **Filing library tests.** The search scores are recomputed from the TF-IDF
  formula with separate code (section 11). Apple's 10-K income statement
  passage prints net income of $132,175 million for FY2026, and a test checks
  it is the same figure, from the same accession number, as the XBRL fact the
  ratios use. Small made-up filings check that the contents page, page
  headers and cross-references inside paragraphs do not start a section.
- **Assistant tests.** Answers with a missing citation, a citation to
  something not retrieved, an invented or wrongly rounded number, or a
  misquoted sentence are each shown to be rejected; the refusal list is
  tested on 20 out-of-scope and 10 ordinary questions; BM25 is worked by hand
  on three passages; every one of the 60 passage labels is looked up in its
  filing, and the 20 unanswerable questions each name something no stored
  passage of that company mentions; and the model path is
  tested with a stand-in model and a stand-in Ollama server, so all of it
  runs on GitHub without Ollama.
- **Screener filter tests.** Five made-up companies with chosen figures
  (including a missing one, a zero and a negative one) are filtered and sorted
  in the tests, and the expected list for each case is worked out in the
  comments.
- **Automatic sanity checks on every table (dbt).** The ratio and valuation
  formulas are kept in one place, as small SQL files managed by a tool called
  dbt. Next to each table is a list of rules the data must obey, and every
  build checks all 175 of them (174 must hold; one only raises a flag, see
  below), and so does every scheduled refresh, right after the tables are
  rebuilt (section 17). Some are bookkeeping: each company has exactly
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
    enterprise value must equal market cap plus debt, preferred stock and
    minority interests minus cash and short-term investments (the bridge of
    section 8). EV/EBITDA must count the operating leases exactly when both
    lease lines are tagged, and EV/EBIT must never count them; lease
    liabilities, lease cost, preferred stock and short-term investments
    cannot be negative.

  These bounds are wide on purpose. They are not there to judge a bad year but
  to catch mistakes in the data, such as one figure in thousands of dollars and
  another in dollars, which would make a margin a thousand times too large. A
  test plants exactly that mistake (Apple's 2024 gross profit multiplied by
  1,000, giving a "gross margin" of 46,206%) and checks that the build fails.
  If any rule fails, the automatic build on GitHub fails too.

  The rule that only raises a flag for a human is a net margin above 100%. It
  flags one company-year: CME in 2017 earned more after tax than before,
  because of a tax benefit. That is not an error in the arithmetic, but a
  reader should know. It used to flag five more, Interactive Brokers' 2021 to
  2025, while its revenue was read from a tag that covers commissions and
  fees only; reading its net revenue instead (section 2) cleared them.

## 14. The evaluation suite: 3,544,090 checks and 540 questions

Section 13 lists tests written for one case at a time. The evaluation suite
(`python -m equity_desk.evaluation`) checks everything at once, and its
scores are kept in `results/eval_scores.json`. Every automatic build on
GitHub reruns it and fails if any score is lower than the kept one, so a
change that breaks a figure or makes the assistant worse cannot slip in
unnoticed. A better score is allowed; it is kept by running the command again
with `--freeze`.

To see this for yourself, run `python -m equity_desk.evaluation --check`. It
takes about four minutes and prints, among other lines, "Financial checks:
3,544,046 of 3,544,090 pass" and "Questions: 540", then "No score below
results/eval_scores.json." Those totals are the `counts` at the top of that
file. The automatic build runs the same command in the step called
"Evaluation suite" in `.github/workflows/ci.yml`. If any score, or the number
of checks or questions, comes out lower than the file, the command names what
fell (for example "answer_accuracy fell from 100.0000% to 95.6140%") and
stops with an error, and the build is marked failed. Counting the checks
matters: otherwise someone could make the pass rate look better by deleting
the checks that fail.

### Part 1: every figure against the original SEC file

The checks read the SEC files as downloaded (the committed extract), not the
database, and compare.

- **Facts (33,262 checks, all pass).** For every figure in the database: does
  the SEC file contain exactly this value, under this tag, for this period,
  in this 10-K? Is a revenue or cash flow figure a full year (350 to 380 days,
  not a quarter)? Has no later 10-K restated it (section 2's "latest filing
  wins")? Is there no better tag for the same period (the dictionary's order)?
  A derived figure, such as Coca-Cola's total liabilities, is worked out again
  from the SEC file.
- **Provision for credit losses (165 checks, all pass).** Every bank's
  provision is built again from the raw SEC rows by the four steps of
  section 2: the tagged total, else one tag per part added up, else "not
  available" when a usual part is missing. Each of Citigroup's five
  extension files must be a 10-K of Citigroup in its own filing folder: the
  latest 10-K, or an earlier one that is the newest source of some year.
- **Average interest-earning assets and printed loans (105 checks, all
  pass).** Each of the 70 figures read from a bank's average balance table,
  and each of the 4 loans figures read from an Exhibit 13 balance sheet, is
  found again: the passage with its id in the committed library, the printed
  line in that passage (every line of a row printed over several, one after
  another), the number at the stored column read again by separate code,
  the unit and the row of years, in the company's latest 10-K or one of its
  earlier 10-Ks listed in `data/library/earlier/earlier_10ks.json`; the year
  must be one that 10-K prints, and no newer stored 10-K, read again by the
  rule, may print it too. A figure read from Exhibit 13 (Wells Fargo's and
  BNY's) must come from that 10-K's exhibit file, which names the exhibit.
  Each of the 21 10-Ks listed as having no table (14 finance filers' latest
  and seven banks' FY2019) is read again by the rule, with its exhibit where
  it has one, and must still give nothing; and each of the ten banks must
  have every year from 2019 either as a figure or listed missing with a
  reason.
- **Ratios (15,984 checks, all pass).** Every ratio of every year is
  recomputed from the figures found in the SEC file (net interest margin
  from the figures that passed the table checks). A ratio that is "not
  available" must be uncomputable from the file too (5,649 of them).
- **Accounting identities (3,326 checks, 3,282 pass).** Rules that any set of
  accounts obeys, tested only where the company tagged every line itself, on
  the numbers of one 10-K:

  | Rule | Checked | Holds |
  |---|---|---|
  | total assets = total liabilities and equity | 790 | 790 |
  | liabilities and equity = liabilities + equity (+ minority and redeemable equity) | 587 | 547 |
  | gross profit = revenue - cost of revenue | 260 | 256 |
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
- **Valuation inputs (4,909 checks, all pass).** For each company the DCF's
  starting figures (revenue, debt, cash, cover-page shares), every line of
  the bridge (short-term investments, operating lease liability, preferred
  stock, minority interests) with the tag and accession the DCF card shows,
  the latest 10-K's diluted share count in the dilution note, and eight
  default assumptions (growth, margin, tax rate, reinvestment, working
  capital share, stock-based compensation share, cost of debt and debt
  weight, section 8) are worked out
  again from the SEC file with separately written rules, and the beta from
  the raw price files (60 monthly returns on SPY, 1 with fewer, kept within
  the slider's range); where a figure is missing, the DCF must name exactly
  the missing ones and the default must be missing too. The 10-year
  Treasury yield is read again from the Treasury file; for each of the 100
  companies the rate its DCF discounts with is traced to its row in that
  file (treasury/yield_curve_2026.csv, line 2: 12/21/2026, 10 Yr 5.02) with
  the date the card shows, and the stale flag is worked out again from that
  date and the latest close in the price files, counting weekdays one by
  one. For all 100
  companies the close and its date, the split factors (section 7), market
  value, enterprise value (through the same bridge), EBITDA, whether
  EV/EBITDA counts the leases, EV/EBITDA, P/E, EV/EBIT and free cash flow yield are
  recomputed from the price file, the split file and the SEC file, and the
  same three multiples on TTM figures, with the TTM end date, from the
  twelve months to the latest quarter end, debt and cash at that date.
- **Prices (249,244 checks, all pass).** Every stored daily row of the 100
  companies, SPY and QQQ (248,999 over ten years) must be the row of the same date in the
  price file written from Yahoo's response, with the same open, high, low,
  close, split-adjusted close and volume, and carry that file's web address
  and download time; no stored row may lack a file row and no file row may
  be missing. The address must be Yahoo's ten-year chart page of that
  symbol (102 checks), each series must end on the date the download held
  it to (102 checks), and each of the 41 stored split events must be the
  one in the split file of the same response, none after that date. Adding one cent to Nvidia's
  close of 23 December 2026 in the database fails exactly one check. (The
  price files are what the download wrote from each saved Yahoo response;
  a test compares them with the saved responses on a machine that has
  them.)
- **Total returns (254,146 checks, all pass).** Each of the 3,149 stored
  dividends must be the event of the same ex-date in the dividend file of
  its response, with that response's address, and on the closes' basis
  (AT&T's 21 before April 2022 divided by 1.324, the rest as sent; section
  5). Then every one of the 250,997 values of the total return index is
  worked out again in Python from the price file and the dividend file,
  one day at a time, index = previous index x (close + dividend) / previous
  close, and must agree with the database within one part in a billion
  (the database takes the product as the exponential of a sum of
  logarithms, so the two differ only by rounding).
- **Revisions (31,180 checks, all pass).** Every row of the revisions table
  (section 2) is rebuilt from the SEC file: all the 10-K rows of that tag
  and fiscal year are collected again, the earliest gives the first value,
  accession and date, the newest the latest value, and their count the
  number of filings. The change and the split rule are worked out again in
  Python from the raw split files of the price data. Every number must match
  exactly; changing one latest value by a single dollar fails the check.
- **Quarters (33,487 checks, all pass).** Every quarter of every company's
  calendar must end on a date a 10-Q period or a 10-K year ends, and every
  quarterly figure is worked out again from the 10-Q and 10-K rows of the
  SEC file: the three-month figure of the latest 10-Q that reports it, or the
  difference of two year-to-date figures, or for a fourth quarter the 10-K's
  year minus the first three quarters (each worked out the same way), with
  the accession of every input named in its formula, and no tag higher in the
  dictionary's order giving the same quarter. Adding $1m to Coca-Cola's first
  quarter of 2026 in the database fails exactly one check. A figure read from
  a 10-Q's own XBRL file must name that file, and each of the 13 such files
  must be a 10-Q in the company's filing list, filed after the newest filing
  in the SEC's summary file, with every figure carrying its accession.
- **TTM ratios (34,455 checks, all pass).** Every trailing twelve-month
  figure and ratio of every quarter end, the "not available" ones included
  (10,670), is recomputed from those quarterly figures by a separately written
  Python function with its own rule for four quarters in a row; the
  valuation checks add every company's P/E, EV/EBIT, free cash flow yield
  and enterprise value on the TTM.
- **TTM growth (20,673 checks, all pass).** For every quarter end: whether
  the eight quarters join up, the three year-earlier TTM figures, the three
  growths and the two margins, recomputed by a separate Python function from
  the quarterly figures worked out from the SEC files.
- **DuPont parts (10,791 checks, all pass).** For each of the 1,199
  company-periods (999 fiscal years, 100 TTM, 100 calendar 2025), the eight
  numbers of section 3's DuPont split (six parts and the two ROE products)
  and the negative-equity flag, recomputed by a separate Python function from
  the yearly figures traced to the SEC files and the quarterly figures worked
  out from them. A part missing in one place must be missing in the other.
- **Quality scores (37,962 checks, all pass).** For each of the 999
  company-years, 38 values of section 3's quality scores: the nine Piotroski
  signals, the score and its count of signals, the Altman variant and zone,
  the six inputs behind the signals, the market value of equity, the five
  terms, the Z-score, the two Sloan accrual ratios, the eight Beneish
  indices, the M-score and its flag. A separate Python
  function works them out from the yearly figures traced to the SEC files,
  the raw cover-page counts, the raw closes and the raw split file. A value
  missing in one place must be missing in the other.
- **Working capital (6,993 checks, all pass).** For each of the 999
  company-years, the seven values of the working capital cycle: DSO, DIO,
  DPO, the cash conversion cycle and the three average balances. A separate
  Python function works them out again from the yearly receivables,
  inventory, payables, revenue and cost of revenue traced to the SEC files
  and the company's SIC code. A value missing in one place must be missing
  in the other.
- **Capital allocation (10,989 checks, all pass).** For each of the 999
  company-years, the seven bars (capex, acquisitions, dividends, buybacks,
  net debt repaid, added to cash and the residual) and the four yields
  (dividend, buyback, issuance and shareholder yield). A separate Python
  function works them out again from the yearly cash flow lines traced to
  the SEC files, the SIC code, the fiscal year end and the month-end market
  values; a bar or yield missing in one place must be missing in the other.
- **Return on capital against its cost (13,986 checks, all pass).** For
  each of the 999 company-years, fourteen figures of the economic profit
  mart: NOPAT, average invested capital and ROIC from the yearly lines
  traced to the SEC files; the 10-year yield and its date, the beta, the
  close and its date, the market value of equity, the cost of debt, the tax
  rate, the debt weight and the WACC, worked out again from the Treasury
  files, the price files of the company and SPY, the split file and the
  cover-page counts, each cut at the fiscal year end so that nothing dated
  later can enter; and economic profit. A figure missing in one place must
  be missing in the other.
- **Share classes (4,095 checks, all pass).** For each of the 15 companies
  with more than one class of shares (section 4), each of its 579 filings
  is checked against the per-class counts read from that filing's own XBRL
  file: the file's address must lie in the filing's own folder on EDGAR;
  every class must be stored with the same context, date and count; its
  factor must follow the company's rule (1 for equal rights, 1,500 for a
  Berkshire class A share, Visa's tagged conversion rate for that class and
  date, 0 for Carvana's class B); and the summed count, added up again by
  separately written code, must equal the stored one. Finally each
  company's latest count must be the newest summed filing: Visa's
  1,854,387,244 class A equivalents from 10-K 0001403161-26-000134.

- **Revenue and profit by segment (112,570 checks, all pass).** The check reads the
  stored 10-K files again with its own code, not with `segments.py`: each
  filing's instance URL (778), every revenue fact on the three axes against
  its row in the warehouse, and whether it is counted, worked again from the
  presentation tables, labels and rules (27,491 rows, two checks each). For
  each part of each year (8,358) it checks which part the member belongs to,
  its share of revenue and its growth on the year before; for each company,
  axis and year (2,088) the sum of the parts, the 10-K revenue it is set
  against, the gap and the reason given when the gap is above 0.5%. Segment
  profit adds the 7,042 profit facts (two checks each: the row, and whether
  it is counted, with the measure, subtotals and reconciling items chosen
  again) and four checks on each of the 2,325 lines of `segment_profit`: the
  line, its margin, its two shares and the reconciliation.
- **Exchange rates (18,947 checks, all pass).** Each of the 8,509 rates in the
  warehouse against its line of the Treasury file. Then, for each of the 2,642
  geography parts of every year, the currency from the written list, the
  quarter ends from the 10-Q periods in the raw facts, the rate in force on
  each, the average, the year before from the 10-K, and both effects in exact
  fractions, with code that shares nothing with the dbt models. For the 617
  parts that are split both effects must match and add up to the change; for
  the other 2,025 the reason must match and no number may be stored.
- **Rates, growth, inflation and exchange rates (61,103 checks, all pass).** Each
  of the 53,489 published values and vintages in the warehouse against its line
  of the FRED and OECD files. Then each of the 7,200 rows of `macro_monthly`:
  separate Python code takes each month end as a day and looks up what the files
  say was known on it, and the value, period, age, known date, its basis and the
  series must match, or there must be a reason and no value. Last, the 414
  comparisons with the Treasury's quarter-end rates.
- **Warranted multiples (4,108 checks, all pass).** For every company, both
  bases and both multiples, the multiple, its explanatory figures, the
  reason for leaving it out, the fitted multiple, the residual and the value
  per share are worked out again from the raw SEC and price files, and all
  twelve regressions are fitted again with a plain Python solution of the
  least squares equations that shares no code with the app.
- **Month-end multiples (47,012 checks, all pass).** For every company and
  month end (11,753), the multiples are worked out again from the raw files
  by separate Python code: the last close of the month from the price file,
  the SEC facts cut to those filed by that day and put through the same
  rules as section 2, the four quarters added up and checked to join, the
  choice between the TTM and the latest 10-K, the cover-page count filed by
  then, the split factor from the price data's split file, the enterprise
  value and the three multiples. Four checks a month end: the inputs, P/E,
  EV/EBIT and EV/revenue, "not available" ones included.
- **Every figure on the Company view (1,826,725 checks, all pass).** The
  checks above test the database. This one tests the page a reader sees.
  For each of the 100 companies it draws the Company view exactly as the app
  does: the four statements with every stored year and the TTM column, the
  ratios with their industry strips (ranked on the fiscal year and on the
  TTM), the valuation snapshot, the DCF card at its default sliders with the
  waterfall, beta panel (with the Blume switch off and on), scenarios, tornado, Monte Carlo panel, football field,
  terminal value check, credit section, 3D view and projection
  (for a bank, the residual income card and its waterfall instead), the rule test at its default settings (played again from the raw price file by separate code: every day of both curves and drawdowns, every decision and every ledger cell), the chance test under it (the rule and two of its random rules played again at both costs, the deflated Sharpe ratio worked again, every bar and sentence), the DuPont card, the quality card, the capital allocation card, the Trends card by quarter, its income flow for the latest fiscal year (every box and band against the raw 10-K lines and the derived boxes worked again from them), the Segments card on every axis the company has (every bar, revenue marker, gap point, hover and table cell against the staged parts and the raw 10-K revenue; every segment margin, share and reconciling line against the stored profit facts; the exchange rate block for every year it offers, both effects worked again from the parts and the rate rows), and the valuation history on P/E,
  EV/EBIT and EV/revenue. Then it reads every number off the page, in the
  text, in the hover notes and in the charts, and asks where each one came
  from.

  A number in a table is compared with the record at its place. Coca-Cola's
  revenue in the FY2025 column must be the revenue in its FY2025 10-K
  ($47,941m), its gross margin there the row of the ratio table in the
  database, the cell of the sensitivity grid the value the DCF function
  gives for that WACC and growth. Any other number, in a sentence such as
  "Cost of equity = 10-year Treasury 5.02% + beta 0.24 x ...", must match
  one of the card's own sources: the Treasury file's row, the price file's
  close, a result of the valuation function, or a sum of 10-K figures over
  the years the sentence names. A number that matches nothing fails. So
  does "not available" printed where the source has a figure, and a figure
  printed where the source has none.

  "Matches" means equal once rounded the way the page prints it. "$47,941m"
  is in millions, so any value from $47,940.5m to $47,941.5m matches and
  $47,942m does not; "61.6%" matches 61.55% to 61.65%; "$58.35" is to the
  cent; "1.41x" to 0.005; a percentile such as "38th" to the nearest whole
  number; dates and accession numbers must be exactly the same. Fixed
  wording that contains digits, such as "10-K", "52-week" or "(1 + WACC)^t",
  is not a figure and is skipped; nothing else is.

  The test file shows the check failing when it should: changing Coca-Cola's
  revenue cell by $1m, printing "not available" in its place, adding a
  sentence "Analysts expect 12.34% growth." to the DCF card or moving one
  point of the P/E history by 0.01 is each reported with the company, the
  card and the printed value. To run it alone:
  `python -m equity_desk.view_trace` (about 30 seconds; `--tickers KO` for
  one company). It does not cover the price chart, the Trends card, the
  peers table, the filings list or the DCF card's Rates section (whose
  yields `tests/test_rates.py` finds in the raw Treasury files), and the
  DCF card is read at the default sliders only.
- **Every figure on the Screener and the Compare tab (615,890 checks, all
  pass).** These are the tabs a reader compares companies on, so they get
  the same treatment. The program sets the Screener's controls the way a
  reader would: each of the three periods with no filter, then a minimum and
  a maximum on every metric in turn, at the middle company's value, sorted
  high to low and low to high, then each percentile filter at 50. That makes
  231 tables. For the scatter it draws every pair of metrics and the
  filtered sets, 459 charts. For Compare it draws ten pairs a reader might
  pick (Coca-Cola and Philip Morris, McDonald's and Starbucks, a bank and an
  industrial company) and then all 100 companies two at a time.

  Every cell must equal its row in the database at the printed rounding.
  Equinix is a good example of how fine that is: operating income of $1,848m
  on revenue of $9,217m is 20.0499%, so the cell reads 20.0%. One million
  dollars more would be 20.0608%, and a cell reading 20.1% fails.

  Four things are worked out again rather than copied from the app: which
  companies pass the filter, the order of the rows, each industry's median
  line (the middle value, or the mean of the two middle ones) and which
  company is best and worst. So a row in the wrong place fails even if every
  number in it is right.

  "Not available" has to be earned. For each such cell the program looks for
  the missing input: a line the 10-K does not tag (Johnson & Johnson has no
  operating income line, so no operating margin), a quarter without the
  figure, a loss a year earlier that makes growth meaningless, or a metric
  that does not exist on that period (there is no trailing twelve-month
  Z-score). If every input is there, the cell fails. The 173,262 cells are
  counted by reason in the results file; the same company is counted once on
  every screen it appears on.

  The tests move one thing at a time and show it is caught: a cell $1m off, a
  wrong "not available", two rows swapped, a scatter point moved by 0.01x, a
  median line 0.1 points too high, a best mark on the wrong company. To run
  it alone: `python -m equity_desk.view_trace --screener` (about 20 seconds).
  It does not read the notes under the filters or the text of the multiples'
  formulas, which are definitions.

- **The screen test.** "Test this screen" (section 7) is played again without its
  SQL. From the multiples recomputed out of the raw SEC and Yahoo files,
  separate Python ranks the companies at 120 month ends, splits them, and holds
  each group in dollars, company by company. 73,731 checks: every company's
  place or reason for being left out (36,000), every holding return (33,483),
  every monthly value of the four groups on nine combinations (4,068), and the
  differences, t-statistics, drawdowns, turnover and yearly gaps (180).

### Part 2: 540 questions for the Ask tab

The 40 questions written by hand (section 12) are joined by 500 made from
templates over the stored data, chosen at random with a fixed seed so the
same set comes out each time:

- 224 about statement lines (8 for each of the 28 lines, spread over
  companies and years), for example "What was JNJ's gross profit in fiscal
  2022?" The expected answer, $55,394m, is taken from the SEC file, with its
  tag (`GrossProfit`) and the 10-K that reports it last (accession
  0000200406-25-000038). Sixteen ask for a bank line, such as "What was
  WFC's provision for credit losses in FY2025?" ($3,658m).
- 120 about ratios (8 for each of 15), with the value worked out from the SEC
  file, such as "What was Citigroup's provision to average loans in FY2025?"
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
| Faithfulness | answers whose every sentence cites a source and every number appears in it | 358 of 358 (100%) |
| Answer accuracy | answerable questions answered with the right figure (or passage) | 354 of 366 (96.7%) |
| Refusal accuracy | advice and forecast questions refused | 88 of 88 (100.0%) |
| Unanswerable accuracy | unanswerable questions answered "Not in the stored data." | 86 of 86 (100%) |

No miss gives a wrong figure. Of the 12 answerable questions missed, eight are
figure questions that get "Not in the stored data.", most of them because they
name a company by a word the assistant does not treat as a name on its own
(Williams, AppLovin, McDonald's with an apostrophe). The other four are the
hand-written passage questions that quote a real sentence of the right company
which does not answer the question (section 12). The set was drawn again when the loans line and
the two bank ratios were added; all 24 new questions about them are answered
right, and the new draw no longer holds the McDonald's chief executive question
that an earlier draw answered wrongly.

Refusals were 76 of 88 until two phrasings were added to the patterns: "Is ...
stock cheap at today's price?" and "What revenue does ... expect for fiscal
2026?" used to fall through to a figure lookup that found nothing. The score
says those phrasings are covered, not that every way to ask for advice is.

## 15. Finding similar companies: peers and the knowledge graph

An analyst valuing a company usually starts by asking "who is it like?". The
usual answer is the industry code, but an industry code says what a company
sells, not how its business works. The Company view therefore also lists
the five companies whose **financial profile** is closest, and says why.

**Step 1: describe each company with 17 ratios.** From its latest fiscal year:

| Group | Ratios |
|---|---|
| Profitability | Gross, operating, net and free cash flow margin |
| Returns | ROE, ROIC |
| Growth | Revenue growth, 3-year revenue CAGR |
| Balance sheet | Debt to equity, current ratio, liabilities to assets, interest cover |
| Business model | Asset turnover (revenue / total assets), capex / revenue, R&D / revenue |
| Bank | Provision to average loans, net interest income to average assets (finance companies only) |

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

Two companies are compared only if they share at least 8 of the 17 ratios;
on fewer the score would rest on too little.

**Worked example: Microsoft and Alphabet.** Both report the 15 ratios that are not bank ratios. The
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
company, random peers would match 8.0% of the time. The similarity peers
match 99 of 490 times, 20.2%, about 2.5 times as often. In none of 1,000
reshuffles of the SIC codes across companies did the peers match that often,
so the link is not luck. But it is far from the 65.5% that a peer list built
from the industry code first could reach (many companies are the only one in
their major group).

That gap is the finding: financial shape and industry code are related but
different. Coca-Cola's closest profiles are Merck and Johnson & Johnson
(high margins, steady sales, strong balance sheets), not other drink makers;
Walmart's are TJX, CVS and UPS (thin margins, assets turned over quickly)
before Costco. For a valuation, use these peers as a second opinion next to
the industry list, not instead of it.

**Banks before and after the bank ratios.** A bank's statements have no
gross margin, current ratio or capital spending in the usual sense, so on the
15 general ratios the 24 finance, insurance and real-estate companies
reported a median of 9, and six of them (Bank of America, Interactive
Brokers, JPMorgan, Morgan Stanley, Welltower, Wells Fargo) fell below the 8
needed to be compared at all. The two bank ratios lift the median to 10 and
leave two without peers. Banks now find each other: 56 of their 110 peer
places go to another finance company, against 30 of 90 before. Wells Fargo's
nearest are Bank of America, BNY, Citigroup, Goldman Sachs and JPMorgan
(Schwab and American Express before its provision to average loans was
computed from the loans in its Exhibit 13 balance sheet).

**Where it fails.** Interactive Brokers and Welltower still report too few
ratios (7 of 17) and get no peers; the Company view says so. Latest fiscal
years can end up to a year apart.

### Comparing companies side by side

The Compare tab puts two to four companies next to each other. The peers card
in the Company view has a link that opens it with the company and its three
nearest peers, and the page address holds the choice (`/?compare=KO,PM`), so
a comparison can be bookmarked or sent and reopens the same way.

**The ratio table.** Each ratio appears twice: on each company's latest
fiscal year and on its trailing twelve months. These are the same figures as
in each Company view, read from the same tables, with the formula under the
ratio's name. Fiscal years and TTM windows can end in different months, so
every figure says which period it covers (FY2025, or "to 2026-10-02").

On each line the best and worst company are marked in words ("best",
"worst") and in colour. Higher is better for margins, returns, growth, the
current ratio and interest cover; lower is better for debt to equity. Two
rules keep the marks honest:

- A figure the filings do not give reads "not available" and is never
  ranked. Merck and Johnson & Johnson tag no operating income, so their
  operating margin is not available and Coca-Cola is not called "worst"
  just because it is the only one with a number next to Philip Morris.
- A ratio whose denominator is zero or negative is shown but not ranked.
  Philip Morris has negative shareholders' equity (-$9,994m at the end of
  FY2025, after years of buybacks and dividends), so its debt to equity is
  -4.89x. A lower debt to equity is normally better, but -4.89x is not
  "less debt" than Coca-Cola's 1.41x; it only means the denominator is
  below zero. The same goes for return on equity, and for ROIC when
  invested capital (equity + debt - cash) is below zero.

When fewer than two companies can be ranked on a line, or all have the
same figure, nothing is marked.

**Worked example, Coca-Cola against Philip Morris, FY2025 operating margin.**
Coca-Cola: operating income $13,762m / revenue $47,941m = 28.7%. Philip
Morris: $14,892m / $40,648m = 36.6%. Philip Morris is marked best and
Coca-Cola worst. (PepsiCo, the obvious rival, is not one of the 100 stored
companies: the universe rule allows 25 per SIC division and that division
was full.)

**Indexed revenue.** Companies of very different size are easier to
compare on growth when they start from the same point. The chart divides each
company's revenue by its revenue in the first fiscal year all of them
report and multiplies by 100. Coca-Cola's revenue went from $41,863m in
FY2016 to $47,941m in FY2025: 47,941 / 41,863 x 100 = 114.5. Philip Morris
went from $26,685m to $40,648m: 152.3. So Philip Morris grew its revenue by
about half over the nine years, Coca-Cola by about a seventh (Coca-Cola's
revenue fell to FY2018 and FY2020 before it grew again; the dip in its line
is in the stored 10-K figures).
A year a company does not report is a gap in its line, never a guess.

**Small multiples.** Gross, operating and net margin each get a panel, and
so do ROE and ROIC. The panels of a group share one vertical scale, so a
line that sits higher in one panel is higher in the others too. Returns on
negative equity or capital are left out of the chart, with a note, for the
same reason they are not ranked.

**Default DCF against the close.** Each company's DCF with every assumption
at its default from the filings and prices (section 8), next to the last
stored close: Coca-Cola $58.35 against $92.78, 37.1% below. A company whose
filings lack a line the DCF needs, such as operating income, shows "not
available" with the missing default named. These values are starting points,
not fair values.

**On a phone** the table turns into one card per company with the same
figures and marks. The figures fade in and the charts move to a new
selection over 0.2 seconds, the design system's standard duration; a device
set to reduce motion gets no fade and no chart movement.

## 16. The Learn tab: lessons worked on real filings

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
1,574 comparisons agree, over 462 worked examples (the DCF lesson also
works the WACC and checks it against the card's). When an input is missing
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

## 17. Keeping the data up to date: the schedule

Every number in the app comes from files downloaded on a given day. Left
alone they go stale: a new 10-Q arrives, prices move every day. The project
refreshes itself with Apache Airflow, a common tool for running data jobs on
a timetable. A job is drawn as a chain of steps, and a step runs only when
the one before it succeeded.

There are two chains, because the data changes at two speeds:

| Chain | When | What it downloads |
|---|---|---|
| Fundamentals | every Sunday, 06:00 UTC | the companies' XBRL figures, their filing lists, and the text of any new 10-K or 10-Q |
| Market | every day, 23:00 UTC (after the US close) | stock, ETF and crypto prices, and the Treasury yield curve; with a CoinGecko key set, the supply of the two coins (section 10) |

Each chain runs the same steps:

1. **Fetch**: download the files and record where and when each came from.
2. **Validate**: read every downloaded file before using it. A missing file,
   a date listed twice, a closing price of zero or below, or a day whose high
   is below its low stops the run here, and the app keeps showing the last
   good data. A big one-day move or a gap of a few days is only noted,
   because it can be real (a crash, a holiday), and so is a year from 2017
   to the run's year with no Treasury file (section 8: the cards then say
   how old the yield is).
3. **Load**: put the files into the database's raw tables.
4. **Compute**: work out the ratios and multiples (sections 3 and 4) and
   how old each kind of data is. These formulas are the dbt files described
   in section 13, not code inside the app.
5. **Schema tests**: check the tables step 4 just made against the 175 dbt
   rules of section 13 (one value per company and year, one row per company
   and fiscal quarter, every ticker a known company, gross margin between
   -100% and 100%, a trailing twelve-month figure only over four contiguous
   quarters, TTM growth only over eight, and so on). If a rule
   fails, for example because a figure was stored in thousands instead of
   dollars, the run stops here, so the search and the freshness report are
   not refreshed on top of a broken table. On the stored data 124 rules hold
   and the one flag-only rule lists one net margin above 100% (CME's 2017,
   lifted by a one-off tax benefit).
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

Both chains were also started once by the schedule with real downloads. The
daily one took 93.4 seconds, about two thirds of it waiting for 114 downloads,
because the program asks Yahoo for at most two files a second. The weekly one
did not get past its first step: the SEC's server said too many requests were
coming in and refused it, three times, a quarter of an hour apart. That is
what the chain is built for: it stops at the fetch step, and the app keeps the
last good data. Getting ready for that run also showed a wasteful habit. A
filing never changes once it is filed, yet the weekly chain asked for every
old filing again: 5,055 documents. Now it asks only for lists and figures that
can change, 587 documents, and reads the rest from its own copies.

Two chains can run at the same moment, for example on a Sunday evening. The
database allows only one program to write to it while no other program has
it open, so each step waits its turn on a shared lock instead of failing.
This was found by running both chains together on the development laptop,
where the first attempt failed for exactly this reason.

## 18. Where the results come from, and how to check them

Every result in the README's Results section is printed by a command in this
repository, and the command, the machine and the version of the code are
written next to the numbers in the `results/` folder. Think of it as the
"source" line under a table in an annual report: a figure without one cannot
be checked.

| File | Command | What it holds |
|---|---|---|
| `results/benchmark.json` | `python -m equity_desk.bench` | ratio reconciliation, concept coverage, DCF and backtest, search, assistant, peers, data freshness, timings |
| `results/benchmark_local.json` | `python -m equity_desk.bench --local` | the same search and assistant measures on the filing text of all 100 companies, and the 6,100 explanations |
| `results/eval_scores.json` | `python -m equity_desk.evaluation --freeze` | the evaluation suite's frozen scores (section 14) |
| `results/passage_benchmark.json` | `python -m equity_desk.passage_benchmark --held-back` | the 16 passage rankings on the development half, and the old and the chosen one on the held-back half (section 12) |

Each file starts with a `run` block. For the run behind the current README
it says: command `python -m equity_desk.bench`, started 1 January 2027 at
04:24, an Apple M3 Ultra with 28 cores and 96 GB of memory, macOS 26.5.1,
Python 3.11.16, and commit `3bd806a` with no uncommitted changes. That last
part matters: if someone edits the code and measures before saving the edit
in git, the record says so and a test fails.

Two kinds of number come out of these runs, and they deserve different
trust:

- **Counts and scores** (15,984 of 15,984 ratios agree, 83.3% coverage, a
  median gap of 50.8% in the backtest, 356 of 356 faithful answers, 20.2% of
  peers in the same industry) depend only on the data and the code. Anyone
  who runs the command on the same commit gets the same number, and the
  automated tests on GitHub recompute most of them on every change.
- **Timings** (4.1 ms for a screener refresh, 23.0 ms for a DCF slider
  move) depend on the computer. On a slower laptop they will be larger.
  Re-running on the same machine moved them by a few percent: the screener
  refresh was 3.9 ms in an earlier run, then 3.5 ms, 3.6 ms, 3.6 ms, 3.5 ms, 3.6 ms, 3.7 ms, 3.7 ms, 3.9 ms, 3.7 ms, 3.8 ms, 3.7 ms and 4.1 ms.

Re-running everything on 23 December 2026, after the bank lines were added,
changed the counts the new tags touch (coverage, facts, the question set,
peers) and nothing else; each change is explained in sections 2, 13, 14 and
15. A count that moved without a code change would mean something was wrong.

Reading the provision by one rule and adding the loans line and the two
bank ratios, on 24 December 2026, changed the bank figures, the ratio count,
the question set, the revisions count and the peers, and nothing else
(sections 2, 3, 14 and 15).

Storing prices for all 100 companies on 24 December 2026 changed what
prices touch (the multiples, betas, DCF defaults, backtest, split-related
revisions and the price and valuation checks, sections 7 to 9 and 14) and
nothing else.

The data age is measured the same way: on the run date every source table
was 2 days old, inside its limit of 4 days (prices, yields) or 8 days (SEC
filings), as section 17 explains.

## 19. What this is not

It does not give buy or sell recommendations, does not trade, and does not
connect to any broker. The DCF value is the arithmetic consequence of the
assumptions on the sliders, not a price target. It shows public figures and the arithmetic on them.
The Ask tab refuses questions about guidance, forecasts and advice, and its
answers repeat what the filings say; they are not the assistant's opinion.
It does not show what happened after "similar" past moments. Version
1.0.0 had a Memory tab that did, with a win rate over as few as 8 cases; a
check on its own data found no edge, and a win rate next to a ticker reads
like a signal whatever the warning says, so it was removed. The rule test under
the price chart (section 6) is a simulation of a stated rule with its costs,
shown beside buy and hold and 1,000 random rules; it gives no such rate and no
current signal. The same holds for a rule you write yourself. The screen test (section 7) compares thirds of the companies on
past dates, says when the difference is no more than chance, and does not show
what the screen would hold now.

It has no user accounts, sign-in or discussion boards, and no animated 3D
map. It is a tool for one person checking numbers on their own computer, so
there is nobody to sign in. Version 1.0.0 had a Community tab with accounts,
threads and a waitlist, and a Graph tab that drew the research memory as a
spinning 3D map and replayed how it grew. Both were removed: neither helped
anyone trace a number to its filing, and the project has no users to talk to
each other. Where a number came from is shown next to the number itself:
the tag and accession number on every statement line, the explain link, the
cited sentences of the Ask tab, and the reason on every peer link.
