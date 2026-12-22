"""Measure the pipeline on the committed extract.

1. Ratio reconciliation: every ratio the SQL mart produced is recomputed here
   in plain Python straight from the normalised XBRL facts (not from the
   warehouse tables) and compared. Percentages and multiples must agree within
   0.01 percentage points / 0.0001; dollar amounts within one dollar. A ratio
   that is NULL in SQL must also be uncomputable in Python (missing stays missing).
2. XBRL concept coverage: share of the 25 dictionary concepts found for each
   company's latest fiscal year, with the missing ones listed.
3. Speed: warehouse build time and the latency of the queries behind the
   Company view.

Run:  python -m equity_desk.bench  [--out results/benchmark.json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import date
from pathlib import Path

from . import config, queries
from .concepts import CONCEPTS
from .warehouse import build
from .xbrl_normalise import normalise

PCT_TOL = 1e-4
USD_TOL = 1.0


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def python_ratios(values: dict[int, dict[str, float]]) -> dict[tuple[int, str], float | None]:
    """Recompute every ratio from {fiscal_year: {concept: value}} with plain arithmetic."""
    out = {}
    for y, v in values.items():
        g = v.get
        prev = values.get(y - 1, {})
        prev3 = values.get(y - 3, {})
        gp = g("gross_profit")
        if gp is None and g("revenue") is not None and g("cost_of_revenue") is not None:
            gp = g("revenue") - g("cost_of_revenue")
        debt = (g("long_term_debt") + g("short_term_debt")
                if g("long_term_debt") is not None and g("short_term_debt") is not None else None)
        fcf = (g("operating_cash_flow") - g("capex")
               if g("operating_cash_flow") is not None and g("capex") is not None else None)
        avg_eq = ((g("equity") + prev["equity"]) / 2
                  if g("equity") is not None and prev.get("equity") is not None else None)
        tax_rate = _div(g("income_tax"), g("pretax_income"))
        invested = (g("equity") + debt - g("cash")
                    if None not in (g("equity"), debt, g("cash")) else None)
        nopat = (g("operating_income") * (1 - tax_rate)
                 if g("operating_income") is not None and tax_rate is not None else None)
        rev, rev3 = g("revenue"), prev3.get("revenue")
        cagr = ((rev / rev3) ** (1 / 3) - 1
                if rev is not None and rev3 is not None and rev > 0 and rev3 > 0 else None)
        eps_prev = prev.get("eps_diluted")
        out.update({
            (y, "gross_margin"): _div(gp, g("revenue")),
            (y, "operating_margin"): _div(g("operating_income"), g("revenue")),
            (y, "net_margin"): _div(g("net_income"), g("revenue")),
            (y, "roe"): _div(g("net_income"), avg_eq),
            (y, "roic"): _div(nopat, invested),
            (y, "revenue_growth"): (_div(rev, prev.get("revenue")) - 1
                                    if _div(rev, prev.get("revenue")) is not None else None),
            (y, "revenue_cagr_3y"): cagr,
            (y, "eps_growth"): (g("eps_diluted") / eps_prev - 1
                                if g("eps_diluted") is not None and eps_prev and eps_prev > 0 else None),
            (y, "free_cash_flow"): fcf,
            (y, "fcf_margin"): _div(fcf, g("revenue")),
            (y, "debt_to_equity"): _div(debt, g("equity")),
            (y, "current_ratio"): _div(g("current_assets"), g("current_liabilities")),
            (y, "interest_cover"): _div(g("operating_income"), g("interest_expense")),
        })
    return out


def reconcile(con, extract_dir: Path) -> dict:
    checked = matched = both_missing = 0
    mismatches = []
    for ticker in config.COMPANIES:
        n = normalise(json.loads((extract_dir / "sec" / f"companyfacts_{ticker}.json").read_text()),
                      ticker)
        values: dict[int, dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault(f.fiscal_year, {})[f.concept] = f.value
        expected = python_ratios(values)
        rows = con.execute("SELECT fiscal_year, ratio, value FROM mart.ratios WHERE ticker=?",
                           [ticker]).fetchall()
        for year, name, sql_value in rows:
            py_value = expected[(year, name)]
            checked += 1
            tol = USD_TOL if name == "free_cash_flow" else PCT_TOL
            if sql_value is None and py_value is None:
                matched += 1
                both_missing += 1
            elif sql_value is not None and py_value is not None and abs(sql_value - py_value) <= tol:
                matched += 1
            else:
                mismatches.append({"ticker": ticker, "fiscal_year": year, "ratio": name,
                                   "sql": sql_value, "python": py_value})
    return {"checked": checked, "matched": matched, "both_missing": both_missing,
            "match_rate": matched / checked if checked else None, "mismatches": mismatches[:20]}


def coverage(con) -> dict:
    per_company = {}
    for ticker, year in con.execute("SELECT ticker, max(fiscal_year) FROM staging.fundamentals "
                                    "GROUP BY ticker ORDER BY ticker").fetchall():
        found = {r[0] for r in con.execute("SELECT concept FROM staging.fundamentals "
                                           "WHERE ticker=? AND fiscal_year=?", [ticker, year]).fetchall()}
        missing = [c.key for c in CONCEPTS if c.key not in found]
        per_company[ticker] = {"fiscal_year": year, "found": len(found), "of": len(CONCEPTS),
                               "missing": missing}
    total_found = sum(v["found"] for v in per_company.values())
    total = sum(v["of"] for v in per_company.values())
    return {"overall": total_found / total, "per_company": per_company}


def _ms_stats(samples: list[float]) -> dict:
    s = sorted(samples)
    return {"p50_ms": round(statistics.median(s) * 1000, 2),
            "p95_ms": round(s[min(len(s) - 1, int(0.95 * len(s)))] * 1000, 2),
            "n": len(s)}


def speed(extract_dir: Path, builds: int = 5, query_rounds: int = 40) -> dict:
    build_times = []
    con = None
    for _ in range(builds):
        t = time.perf_counter()
        con = build(":memory:", extract_dir, today=date(2026, 12, 22))
        build_times.append(time.perf_counter() - t)
    view_times = []
    tickers = list(config.COMPANIES)
    for i in range(query_rounds):
        ticker = tickers[i % len(tickers)]
        t = time.perf_counter()
        years = queries.fiscal_years(con, ticker)
        for st in ("income", "balance", "cashflow", "per_share"):
            queries.statement(con, ticker, st, years)
        queries.ratios(con, ticker, years)
        queries.valuation_snapshot(con, ticker)
        queries.price_history(con, ticker)
        view_times.append(time.perf_counter() - t)
    con.close()
    return {"warehouse_build": _ms_stats(build_times), "company_view_queries": _ms_stats(view_times)}


def run(extract_dir: Path = config.EXTRACT_DIR) -> dict:
    con = build(":memory:", extract_dir, today=date(2026, 12, 22))
    counts = dict(con.execute(
        "SELECT 'fundamentals', count(*) FROM staging.fundamentals UNION ALL "
        "SELECT 'xbrl_facts', count(*) FROM raw.xbrl_facts UNION ALL "
        "SELECT 'price_rows', count(*) FROM raw.prices UNION ALL "
        "SELECT 'ratio_rows', count(*) FROM mart.ratios").fetchall())
    result = {
        "extract_retrieved": json.loads((extract_dir / "manifest.json").read_text())["files"][0]["retrieved_at"][:10],
        "companies": len(config.COMPANIES),
        "rows": counts,
        "ratio_reconciliation": reconcile(con, extract_dir),
        "concept_coverage": coverage(con),
    }
    con.close()
    result["speed"] = speed(extract_dir)
    return result


def report(r: dict) -> str:
    rec, cov, sp = r["ratio_reconciliation"], r["concept_coverage"], r["speed"]
    lines = [
        f"Extract retrieved {r['extract_retrieved']}, {r['companies']} companies, "
        f"{r['rows']['xbrl_facts']:,} annual XBRL facts, {r['rows']['price_rows']:,} price rows",
        "",
        f"Ratio reconciliation: {rec['matched']:,} of {rec['checked']:,} ratio values match an "
        f"independent Python recomputation ({rec['match_rate']:.2%}); "
        f"{rec['both_missing']:,} are missing in both",
        f"Concept coverage (latest fiscal year): {cov['overall']:.1%} of 25 concepts",
    ]
    for t, v in cov["per_company"].items():
        lines.append(f"  {t} FY{v['fiscal_year']}: {v['found']}/{v['of']}, missing: "
                     f"{', '.join(v['missing']) or 'none'}")
    lines += [
        f"Warehouse build from extract: median {sp['warehouse_build']['p50_ms']} ms "
        f"(n={sp['warehouse_build']['n']})",
        f"Company view queries: median {sp['company_view_queries']['p50_ms']} ms, "
        f"p95 {sp['company_view_queries']['p95_ms']} ms (n={sp['company_view_queries']['n']})",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Benchmark equity-desk on the committed extract")
    ap.add_argument("--out", type=Path, default=config.ROOT / "results" / "benchmark.json")
    args = ap.parse_args(argv)
    r = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(r, indent=2, default=str) + "\n")
    print(report(r))
    if r["ratio_reconciliation"]["mismatches"]:
        raise SystemExit("ratio reconciliation found mismatches")


if __name__ == "__main__":
    main()
