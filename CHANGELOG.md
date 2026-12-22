# Changelog

All notable changes to this project are listed here. The format follows
Keep a Changelog.

## [Unreleased]

- Expand the research universe from 5 to 100 large US filers chosen from the SEC ticker map by a stated rule, derive total liabilities, SG&A and short-term debt (with commercial paper) where companies do not tag them, and report concept coverage per company, concept and SIC division. ([#22])
- Move the ratio, valuation, fundamentals and freshness SQL into a dbt-duckdb project with staging views and 57 schema tests (unique keys, not null, relationships, accepted ranges on margins); `dbt build` runs in CI and a failing test fails the build, while the app runs the same model files without dbt. ([#23])
