"""One-command refresh: fetch the public data, then rebuild the warehouse.

  python -m equity_desk.refresh            # fetch (using the raw cache) and build
  python -m equity_desk.refresh --offline  # dry run: build from the committed extract, no network

The scheduled version of the same steps (an Airflow DAG with fetch, validate,
load, compute and index tasks) is planned in docs/ROADMAP.md; it will call these
same functions.
"""

from __future__ import annotations

import argparse
import time

from . import config
from .warehouse import build


def refresh(offline: bool = False, force: bool = False, db_path=None) -> dict:
    timings = {}
    if not offline:
        from .fetch import fetch_all
        t = time.perf_counter()
        fetch_all(refresh=force)
        timings["fetch_s"] = round(time.perf_counter() - t, 2)
    t = time.perf_counter()
    con = build(db_path or config.DB_PATH, library_dir=config.LIBRARY_DIR)
    timings["build_s"] = round(time.perf_counter() - t, 2)
    fresh = con.execute("SELECT table_name, row_count, age_days FROM mart.freshness "
                        "ORDER BY table_name").fetchall()
    con.close()
    return {"timings": timings, "freshness": fresh}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Fetch public data and rebuild the warehouse")
    ap.add_argument("--offline", action="store_true", help="skip the download step")
    ap.add_argument("--force", action="store_true", help="ignore the raw download cache")
    args = ap.parse_args(argv)
    out = refresh(offline=args.offline, force=args.force)
    for name, rows, age in out["freshness"]:
        print(f"{name:22s} {rows:>8,d} rows  {age} days old")
    print("timings:", out["timings"])


if __name__ == "__main__":
    main()
