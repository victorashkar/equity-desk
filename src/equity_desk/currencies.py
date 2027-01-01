"""The Currencies tab's numbers: one score per G10 currency against the US
dollar at each month end, made of five factors.

Everything is worked out in SQL; this module only reads it. The rules, in
order, with the model that carries each one out:

1. Inputs (mart.currency_factor_inputs). Every published figure a factor
   needs, as known on the month end (macro.py, rule 3). A country and the
   United States are always compared for the same month or quarter: the newest
   one both had published that day, no older than the macro layer allows.
2. Factors (mart.currency_factors, `value`). Rates: the 3-month change in the
   10-year yield less the US one. Carry: the 3-month rate less the US one.
   Growth: four quarterly growth rates compounded, less the same for the US.
   Inflation: the 12-month rate less the US one. Trend: the dollar rate at the
   end of last month over the one 12 months before this month end, less 1.
3. Points. Each factor's z-score across the currencies that have it that month
   (at least `min_currencies`, sample standard deviation), times the factor's
   written sign, held between -cap and +cap.
4. Score (mart.currency_scores). The average of the points, every factor the
   same weight; fewer than `min_factors` factors, no score. A factor that is
   missing is left out with its reason, never counted as zero.

The factors, their signs and the limits are written tables
(data/reference/currency_factors.csv, currency_score_rules.csv), fixed before
any return was looked at; nothing in this project fits them to returns.

A score places a currency among the nine. It describes published figures: it
is no forecast and no advice.

CFTC positioning stands beside the score and never enters it. It is read from
mart.futures_positioning (pull request 206) where the warehouse has it.
"""

from __future__ import annotations

from . import macro

CODES = [c for c in macro.CURRENCIES if c != "USD"]
NAMES = {"EUR": "Euro", "JPY": "Japanese yen", "GBP": "British pound", "CAD": "Canadian dollar",
         "AUD": "Australian dollar", "NZD": "New Zealand dollar", "CHF": "Swiss franc",
         "SEK": "Swedish krona", "NOK": "Norwegian krone"}
NO_POSITIONS = "this warehouse holds no CFTC positions"


def _dicts(con, sql: str, params=()) -> list[dict]:
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def factors(con) -> list[dict]:
    """The five factors in their written order: label, measure, unit, sign, why."""
    return _dicts(con, "SELECT * FROM raw.currency_factors ORDER BY position")


def rules(con) -> dict[str, float]:
    return dict(con.execute("SELECT rule, value FROM raw.currency_score_rules").fetchall())


def months(con) -> list[str]:
    """Every month end with at least one score, newest first."""
    return [r[0] for r in con.execute(
        "SELECT DISTINCT CAST(month_end AS VARCHAR) FROM mart.currency_scores "
        "WHERE score IS NOT NULL ORDER BY 1 DESC").fetchall()]


def scores(con, month_end: str) -> list[dict]:
    """The nine currencies of one month, highest score first, those without a
    score last."""
    return _dicts(con, "SELECT * REPLACE (CAST(month_end AS VARCHAR) AS month_end) "
                  "FROM mart.currency_scores WHERE month_end = CAST(? AS DATE) "
                  "ORDER BY score DESC NULLS LAST, currency", [month_end])


def parts(con, month_end: str) -> dict[tuple[str, str], dict]:
    """{(currency, factor): its row of mart.currency_factors} at one month end."""
    return {(r["currency"], r["factor"]): r for r in _dicts(
        con, "SELECT * FROM mart.currency_factors WHERE month_end = CAST(? AS DATE)", [month_end])}


def inputs(con, currency: str, month_end: str) -> list[dict]:
    """The published figures behind one currency's factors, in their order."""
    return _dicts(con, "SELECT i.* REPLACE (CAST(i.period_end AS VARCHAR) AS period_end, "
                  "CAST(i.known_on AS VARCHAR) AS known_on), s.frequency "
                  "FROM mart.currency_factor_inputs i "
                  "JOIN raw.currency_factors f ON f.factor = i.factor "
                  "LEFT JOIN raw.macro_series s ON s.currency = i.area AND s.concept = i.concept "
                  "AND s.series_id = i.series_id "
                  "WHERE i.currency = ? AND i.month_end = CAST(? AS DATE) "
                  "ORDER BY f.position, i.leg_order", [currency, month_end])


def history(con, currency: str) -> list[dict]:
    """Every month of one currency: its score and {factor: contribution}."""
    out = _dicts(con, "SELECT CAST(month_end AS VARCHAR) AS month_end, score, factors, missing, reason "
                 "FROM mart.currency_scores WHERE currency = ? ORDER BY month_end", [currency])
    got: dict[str, dict[str, float | None]] = {}
    for m, f, v in con.execute("SELECT CAST(month_end AS VARCHAR), factor, contribution "
                               "FROM mart.currency_factors WHERE currency = ?", [currency]).fetchall():
        got.setdefault(m, {})[f] = v
    return [{**r, "parts": got[r["month_end"]]} for r in out]


def positions(con, currency: str, month_end: str) -> tuple[dict | None, str | None]:
    """(the newest CFTC report published by the month end, None), or (None, why)."""
    if not con.execute("SELECT count(*) FROM duckdb_tables() WHERE schema_name = 'mart' "
                       "AND table_name = 'futures_positioning'").fetchone()[0]:
        return None, NO_POSITIONS
    rows = _dicts(con, "SELECT CAST(report_date AS VARCHAR) AS report_date, "
                  "CAST(known_date AS VARCHAR) AS known_date, lev_share, lev_z, asset_mgr_share, "
                  "asset_mgr_z, reason FROM mart.futures_positioning WHERE currency = ? "
                  "AND known_date <= CAST(? AS DATE) ORDER BY report_date DESC LIMIT 1",
                  [currency, month_end])
    if rows:
        return rows[0], None
    return None, "no report on this currency's futures had been published"
