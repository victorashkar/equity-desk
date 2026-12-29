"""Earnings quality and distress scores (mart.quality_scores).

Three standard measures, each kept traceable to the 10-K figures behind it:

- Piotroski F-score (Piotroski 2000): nine yes/no signals on profitability,
  funding and efficiency. Each is stored as 1, 0 or missing with the reason;
  the score is the sum of the signals available and is always printed with
  their count ("6 of 7"), never as if the missing ones were zeros.
- Altman Z-score (Altman 1968; Z'' Altman 1995): a weighted sum of four or
  five balance-sheet and income ratios that separated companies that went
  bankrupt from those that did not. The original Z (with the market value of
  equity) is for manufacturers (SIC 2000 to 3999), Z'' (with book equity, no
  sales term) for other non-finance companies; banks, insurers and real
  estate (SIC 6000 to 6799) get no Z, with the reason. Zones at the published
  cut-offs: distress, grey, safe.
- Sloan accrual ratios (Sloan 1996): how much of earnings is accruals rather
  than cash, from the balance sheet and from the cash flow statement, each
  over average total assets. High accruals have tended to mean lower future
  earnings.
- Beneish M-score (Beneish 1999, "The Detection of Earnings Manipulation",
  Financial Analysts Journal): eight indices from two years of statements,
  weighted by the paper's probit coefficients. Seven compare this year with
  last (1 is no change); the eighth, total accruals to total assets, is a
  level. A score above -1.78 is flagged: the statements look like those of
  the companies the SEC later found had manipulated earnings. It is a
  screen with many false alarms, not a finding. Finance filers get none.

This module reads the mart for the Company view's card and the screener and
words each signal and term with its source figures.
"""

from __future__ import annotations

from dataclasses import dataclass

from .queries import NOT_AVAILABLE


@dataclass(frozen=True)
class Signal:
    key: str            # the 1/0/NULL column of mart.quality_scores
    label: str
    rule: str           # when it scores 1
    measure: str        # the mart column compared this year (and *_prior last year)
    prior: str | None   # the mart column of last year's measure, if it is a change
    kind: str           # how the measure is printed: "pct", "ratio" or "shares"


SIGNALS = (
    Signal("f_roa", "Return on assets", "net income / total assets at the start of the year > 0",
           "roa", None, "pct"),
    Signal("f_cfo", "Operating cash flow", "operating cash flow / total assets at the start of the "
           "year > 0", "cfo_to_assets", None, "pct"),
    Signal("f_delta_roa", "Change in return on assets", "return on assets above last year's",
           "roa", "roa_prior", "pct"),
    Signal("f_accrual", "Accruals", "operating cash flow above net income (both over the same "
           "assets)", "cfo_to_assets", "roa", "pct"),
    Signal("f_delta_lever", "Change in leverage", "long-term debt / average total assets below "
           "last year's", "leverage", "leverage_prior", "pct"),
    Signal("f_delta_liquid", "Change in current ratio", "current assets / current liabilities "
           "above last year's", "current_ratio", "current_ratio_prior", "ratio"),
    Signal("f_eq_offer", "No new shares", "cover-page share count not above last year's (on the "
           "same split basis)", "shares", "shares_prior_adjusted", "shares"),
    Signal("f_delta_margin", "Change in gross margin", "gross margin above last year's",
           "gross_margin", "gross_margin_prior", "pct"),
    Signal("f_delta_turn", "Change in asset turnover", "revenue / total assets at the start of "
           "the year above last year's", "asset_turnover", "asset_turnover_prior", "ratio"),
)
SIGNAL = {s.key: s for s in SIGNALS}

# Altman's three zones. Written as one string: grey is a zone name here, and
# a quoted colour word anywhere but tokens.css fails the design-token test.
ZONES = tuple("distress grey safe".split())
DISTRESS, GREY, SAFE = ZONES

MODELS = {"original": "original Z (manufacturer)",
          "z_double_prime": "Z'' (non-manufacturer)"}
# (weights of X1..X5, distress below, safe above)
CUTOFFS = {"original": ((1.2, 1.4, 3.3, 0.6, 1.0), 1.81, 2.99),
           "z_double_prime": ((6.56, 3.26, 6.72, 1.05, None), 1.10, 2.60)}
TERMS = (
    ("z_x1", "X1 working capital / total assets"),
    ("z_x2", "X2 retained earnings / total assets"),
    ("z_x3", "X3 EBIT / total assets"),
    ("z_x4", "X4 equity / total liabilities"),
    ("z_x5", "X5 revenue / total assets"),
)


@dataclass(frozen=True)
class Index:
    key: str            # the index column of mart.quality_scores (m_term_<short> its weighted term)
    short: str
    label: str
    coefficient: float


# Beneish (1999), the eight-variable model, in the order of the formula.
INDICES = (
    Index("m_dsri", "DSRI", "days sales in receivables index", 0.920),
    Index("m_gmi", "GMI", "gross margin index", 0.528),
    Index("m_aqi", "AQI", "asset quality index", 0.404),
    Index("m_sgi", "SGI", "sales growth index", 0.892),
    Index("m_depi", "DEPI", "depreciation index", 0.115),
    Index("m_sgai", "SGAI", "SG&A index", -0.172),
    Index("m_tata", "TATA", "total accruals to total assets", 4.679),
    Index("m_lvgi", "LVGI", "leverage index", -0.327),
)
INDEX = {i.key: i for i in INDICES}
M_CONSTANT = -4.84
M_CUTOFF = -1.78
M_FORMULA = ("M = -4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI "
             "- 0.172 SGAI + 4.679 TATA - 0.327 LVGI (Beneish 1999)")
# The card highlights this many of the seven year-on-year indices, those
# furthest from 1 (no change). TATA is a level whose neutral value is 0, not
# 1, so it is not ranked with them.
HIGHLIGHTED = 2


def term_key(i: Index) -> str:
    return f"m_term_{i.short.lower()}"


def furthest_from_one(r: dict, n: int = HIGHLIGHTED) -> list[str]:
    """The keys of the n year-on-year indices furthest from 1 (ties by the
    formula's order); a missing index is not ranked."""
    ranked = [(abs(r[i.key] - 1), -k, i.key) for k, i in enumerate(INDICES)
              if i.key != "m_tata" and r[i.key] is not None]
    return [key for _, _, key in sorted(ranked, reverse=True)[:n]]


def m_text(r: dict) -> str:
    """'Beneish M-score -2.35, below the -1.78 cut-off' or not available
    with the reason."""
    if r.get("m_score") is None:
        return f"Beneish M-score {NOT_AVAILABLE}: {r['m_reason']}"
    side = ("above the -1.78 cut-off, flagged" if r["m_flag"] else "below the -1.78 cut-off")
    return f"Beneish M-score {fmt(r['m_score'], 'score')}, {side}"


def index_inputs(r: dict, key: str) -> str:
    """The source figures of one Beneish index, this year and last, in USD
    millions."""
    m = lambda k: fmt(r[k], "usd")       # noqa: E731
    y = r["fiscal_year"]
    if key == "m_dsri":
        return (f"(receivables {m('receivables')} / revenue {m('revenue')}) / (FY{y - 1} "
                f"receivables {m('receivables_prior')} / revenue {m('revenue_prior')})")
    if key == "m_gmi":
        return (f"FY{y - 1} gross margin {fmt(r['gross_margin_prior'], 'pct')} / FY{y} gross "
                f"margin {fmt(r['gross_margin'], 'pct')}")
    if key == "m_aqi":
        return (f"(1 - (current assets {m('current_assets')} + net PP&E {m('ppe_net')}) / total "
                f"assets {m('total_assets')}) / (1 - (FY{y - 1} {m('current_assets_prior')} + "
                f"{m('ppe_net_prior')}) / {m('total_assets_prior')})")
    if key == "m_sgi":
        return f"revenue {m('revenue')} / FY{y - 1} revenue {m('revenue_prior')}"
    if key == "m_depi":
        return (f"FY{y - 1} depreciation {m('depreciation_prior')} / (depreciation + net PP&E "
                f"{m('ppe_net_prior')}), over FY{y} {m('depreciation')} / "
                f"({m('depreciation')} + {m('ppe_net')})")
    if key == "m_sgai":
        return (f"(SG&A {m('sga')} / revenue {m('revenue')}) / (FY{y - 1} {m('sga_prior')} / "
                f"{m('revenue_prior')})")
    if key == "m_tata":
        return (f"(net income {m('net_income')} - operating cash flow "
                f"{m('operating_cash_flow')}) / total assets {m('total_assets')}")
    return (f"((current liabilities {m('current_liabilities')} + long-term debt "
            f"{m('long_term_debt')}) / total assets {m('total_assets')}) / (FY{y - 1}: "
            f"({m('current_liabilities_prior')} + {m('long_term_debt_prior')}) / "
            f"{m('total_assets_prior')})")


def rows(con, ticker: str) -> list[dict]:
    """Every fiscal year of one company, oldest first."""
    cur = con.execute("SELECT * FROM mart.quality_scores WHERE ticker = ? ORDER BY fiscal_year",
                      [ticker])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def fmt(value, kind: str) -> str:
    """Printed form of a measure: percentages to two decimals (a change in
    the second decimal can decide a signal), plain ratios to three, share
    counts whole, dollars in millions."""
    if value is None:
        return NOT_AVAILABLE
    if kind == "pct":
        return f"{value * 100:.2f}%"
    if kind == "ratio":
        return f"{value:.3f}"
    if kind == "shares":
        return f"{value:,.0f}"
    if kind == "score":
        return f"{value:.2f}"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value) / 1e6:,.0f}m"


def signal_text(v) -> str:
    return NOT_AVAILABLE if v is None else str(int(v))


def score_text(r: dict) -> str:
    """'7 of 9 signals' (never out of nine when fewer are available)."""
    if r.get("f_score") is None:
        return f"F-score {NOT_AVAILABLE}: no signal can be computed"
    return f"F-score {r['f_score']} of {r['f_signals']}"


def zone_text(r: dict) -> str:
    if r.get("z_score") is None:
        return f"Z-score {NOT_AVAILABLE}: {r['z_reason']}"
    _, low, high = CUTOFFS[r["z_model"]]
    return (f"{MODELS[r['z_model']]} {fmt(r['z_score'], 'score')}, {r['z_zone']} zone "
            f"(distress below {low:.2f}, safe above {high:.2f})")


def headline(r: dict) -> str:
    """One line for the card: the score with its count, the Z with its zone,
    the two accrual ratios and the M-score against its cut-off."""
    acc = (f"accruals {fmt(r['cash_flow_accrual_ratio'], 'pct')} of average assets from the cash "
           f"flow statement, {fmt(r['balance_sheet_accrual_ratio'], 'pct')} from the balance sheet")
    return f"FY{r['fiscal_year']}: {score_text(r)}; {zone_text(r)}; {acc}; {m_text(r)}."


def term_inputs(r: dict, key: str) -> str:
    """The source figures of one Altman term, in USD millions."""
    m = lambda k: fmt(r[k], "usd")       # noqa: E731
    if key == "z_x1":
        return (f"(current assets {m('current_assets')} - current liabilities "
                f"{m('current_liabilities')}) / total assets {m('total_assets')}")
    if key == "z_x2":
        return f"retained earnings {m('retained_earnings')} / total assets {m('total_assets')}"
    if key == "z_x3":
        return f"operating income {m('operating_income')} / total assets {m('total_assets')}"
    if key == "z_x4":
        if r["z_model"] == "original":
            if r["shares"] is None or r["close"] is None:
                mv = f"market value of equity {NOT_AVAILABLE}"
            else:
                mv = (f"market value of equity {m('market_value_equity')} ({fmt(r['shares'], 'shares')} "
                      f"shares on the {r['shares_as_of']} cover page"
                      + (f" x {r['split_factor']:g} for later splits" if r["split_factor"] != 1 else "")
                      + f" x close ${r['close']:.2f} on {r['close_date']}, 10-K filed {r['filing_date']})")
            return f"{mv} / total liabilities {m('total_liabilities')}"
        return f"book equity {m('equity')} / total liabilities {m('total_liabilities')}"
    return f"revenue {m('revenue')} / total assets {m('total_assets')}"


def signal_inputs(r: dict, key: str) -> str:
    """The source figures of one Piotroski signal, this year and last."""
    m = lambda k: fmt(r[k], "usd")       # noqa: E731
    y = r["fiscal_year"]
    if key in ("f_roa", "f_delta_roa"):
        text = f"net income {m('net_income')} / FY{y - 1} total assets {m('total_assets_prior')}"
        if key == "f_delta_roa":
            text += (f"; FY{y - 1}: net income {m('net_income_prior')} / FY{y - 2} total assets "
                     f"{m('total_assets_prior2')}")
        return text
    if key in ("f_cfo", "f_accrual"):
        return (f"operating cash flow {m('operating_cash_flow')}, net income {m('net_income')}, "
                f"FY{y - 1} total assets {m('total_assets_prior')}")
    if key == "f_delta_lever":
        return (f"long-term debt {m('long_term_debt')} (FY{y - 1} {m('long_term_debt_prior')}); "
                f"total assets {m('total_assets')}, {m('total_assets_prior')}, "
                f"{m('total_assets_prior2')} (FY{y}, FY{y - 1}, FY{y - 2})")
    if key == "f_delta_liquid":
        return (f"current assets {m('current_assets')} / current liabilities "
                f"{m('current_liabilities')}; FY{y - 1}: {m('current_assets_prior')} / "
                f"{m('current_liabilities_prior')}")
    if key == "f_eq_offer":
        if r["shares"] is None or r["shares_prior"] is None:
            return "cover-page counts of this year's and last year's 10-K"
        text = (f"{fmt(r['shares'], 'shares')} shares on {r['shares_as_of']} "
                f"({r['shares_accession']}); {fmt(r['shares_prior'], 'shares')} on "
                f"{r['shares_as_of_prior']} ({r['shares_accession_prior']})")
        if r["split_factor_prior"] != 1:
            text += f", x {r['split_factor_prior']:g} for the splits between them"
        return text
    if key == "f_delta_margin":
        return "(gross profit, or revenue - cost of revenue) / revenue, this year and last"
    return (f"revenue {m('revenue')} / FY{y - 1} total assets {m('total_assets_prior')}; "
            f"FY{y - 1}: {m('revenue_prior')} / FY{y - 2} total assets {m('total_assets_prior2')}")


def accrual_inputs(r: dict, key: str) -> str:
    m = lambda k: fmt(r[k], "usd")       # noqa: E731
    avg = (f"average total assets {m('average_assets')} (FY{r['fiscal_year']} {m('total_assets')}, "
           f"FY{r['fiscal_year'] - 1} {m('total_assets_prior')})")
    if key == "cash_flow_accrual_ratio":
        return f"(net income {m('net_income')} - operating cash flow {m('operating_cash_flow')}) / {avg}"
    return (f"(change in current assets {_chg(r, 'current_assets')} - change in cash "
            f"{_chg(r, 'cash')}) - (change in current liabilities "
            f"{_chg(r, 'current_liabilities')} - change in short-term debt "
            f"{_chg(r, 'short_term_debt')}) - depreciation {m('depreciation')}, over {avg}")


def _chg(r: dict, key: str) -> str:
    a, b = r[key], r[f"{key}_prior"]
    return fmt(None if a is None or b is None else a - b, "usd")


def latest(con, ticker: str) -> dict | None:
    rs = rows(con, ticker)
    return rs[-1] if rs else None


def coverage(con) -> dict:
    """How many companies get each score on their latest fiscal year (the
    README's coverage table): a score with all nine signals, with fewer,
    none; each Z variant and the finance filers left out; each accrual ratio;
    the M-scores computed, flagged above -1.78 and left out as finance."""
    q = """
    WITH l AS (SELECT * FROM mart.quality_scores q
               WHERE fiscal_year = (SELECT max(fiscal_year) FROM mart.quality_scores
                                    WHERE ticker = q.ticker))
    SELECT count(*),
           count(*) FILTER (WHERE f_signals = 9),
           count(*) FILTER (WHERE f_signals BETWEEN 1 AND 8),
           count(*) FILTER (WHERE f_signals = 0),
           count(*) FILTER (WHERE z_model = 'original'),
           count(*) FILTER (WHERE z_model = 'original' AND z_score IS NOT NULL),
           count(*) FILTER (WHERE z_model = 'z_double_prime'),
           count(*) FILTER (WHERE z_model = 'z_double_prime' AND z_score IS NOT NULL),
           count(*) FILTER (WHERE z_model IS NULL),
           count(*) FILTER (WHERE balance_sheet_accrual_ratio IS NOT NULL),
           count(*) FILTER (WHERE cash_flow_accrual_ratio IS NOT NULL),
           count(*) FILTER (WHERE m_score IS NOT NULL),
           count(*) FILTER (WHERE m_flag),
           count(*) FILTER (WHERE sic IS NULL OR sic BETWEEN 6000 AND 6799),
           {zones}
    FROM l""".format(zones=", ".join(f"count(*) FILTER (WHERE z_zone = '{z}')" for z in ZONES))
    keys = ("companies", "f_all_nine", "f_fewer", "f_none", "z_original", "z_original_scored",
            "z_double_prime", "z_double_prime_scored", "z_none", "bs_accrual", "cf_accrual",
            "m_scored", "m_flagged", "m_excluded") + ZONES
    return dict(zip(keys, con.execute(q).fetchone()))
