# Changelog

All notable changes to this project are listed here. The format follows
Keep a Changelog.

## [Unreleased]

- Expand the research universe from 5 to 100 large US filers chosen from the SEC ticker map by a stated rule, derive total liabilities, SG&A and short-term debt (with commercial paper) where companies do not tag them, and report concept coverage per company, concept and SIC division. ([#22])
- Move the ratio, valuation, fundamentals and freshness SQL into a dbt-duckdb project with staging views and 57 schema tests (unique keys, not null, relationships, accepted ranges on margins); `dbt build` runs in CI and a failing test fails the build, while the app runs the same model files without dbt. ([#23])
- Add technical indicators to the price chart for every stock, ETF and crypto pair: a 50-day SMA and 20-day 2-sigma Bollinger bands on the price, and 14-day Wilder RSI and 12/26/9 MACD panels, each with an on/off toggle; the formulas are tested against hand-worked examples. ([#24])
- Add a Screener tab over the latest fiscal year of all 100 companies: minimum and maximum filters on revenue growth, 3-year CAGR, gross, operating and net margin, ROE, ROIC, debt to equity, P/E, EV/EBIT and FCF yield, sorting on any column and a link from each ticker to its Company view. Missing figures read "not available", sort last and are dropped from a filter only when the user asks; the benchmark times a screener refresh (median 3.6 ms). ([#25])
- Add a DCF card to the Company view: five years of free cash flow from revenue growth, operating margin, tax rate and reinvestment rate, discounted at the stored 10-year Treasury yield plus an editable equity risk premium, with a terminal value. Each assumption has a slider that recomputes the card live, a plain-English explanation and a default derived from the last three fiscal years (left empty, with the reason, when the filings lack a line). The card also shows a discount rate by terminal growth sensitivity grid and a peer P/E and EV/EBIT cross-check; HOW_IT_WORKS walks through Apple's DCF line by line. ([#26])
- Add a valuation backtest (`python -m equity_desk.backtest`, also in the benchmark): the default DCF on each past 10-K of the priced companies, using only the facts, 10-year Treasury yield and share count public on the filing date, compared with the close two years later, with the market-implied terminal growth and whether it lies inside the sensitivity grid. On 20 cases the median absolute gap is 42.2% and 6 of 20 fall inside the grid. The stored Treasury yield curve now starts in 2019. ([#27])
