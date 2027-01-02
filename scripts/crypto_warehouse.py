"""Copies of the warehouse for the browser checks and the Crypto tab's
screenshots, so that neither ever reads the CoinGecko files a user may have
fetched into data/local:

- without(path): as on a fresh clone and in CI, no CoinGecko figure at all;
- made_up(path): the round made-up answers of tests/fixtures/coingecko_made_up,
  so the supply table and the price-gap chart are drawn and can be checked.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import duckdb

from equity_desk import coingecko, config
from equity_desk.transform import load_models, render

MADE_UP = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "coingecko_made_up"
MODELS = ("stg_coingecko_supply", "stg_coingecko_daily", "crypto_supply", "crypto_price_check")
RETRIEVED_AT = "2026-12-22T09:30:05Z"


class _MadeUpAnswers:
    """Stands in for the CoinGecko client: answers from the made-up files."""

    network_calls = 0

    def get(self, url: str, use_cache: bool = False) -> SimpleNamespace:
        coin = url.split("/coins/")[1].split("?")[0].split("/")[0]
        name = f"{coin}_market_chart.json" if "market_chart" in url else f"{coin}.json"
        text = (MADE_UP / name).read_text(encoding="utf-8")
        return SimpleNamespace(json=lambda: json.loads(text), retrieved_at=RETRIEVED_AT)

    def max_requests_in_any_second(self) -> int:
        return 0


def _copy(path: Path, local_dir: Path | None) -> Path:
    shutil.copyfile(config.DB_PATH, path)
    con = duckdb.connect(str(path))
    coingecko.load(con, local_dir)
    models = load_models()
    for name in MODELS:
        m = models[name]
        kind = "VIEW" if m.materialized == "view" else "TABLE"
        con.execute(f"CREATE OR REPLACE {kind} {m.schema}.{name} AS {render(m, models, {})}")
    con.close()
    return path


def without(path: Path) -> Path:
    return _copy(path, None)


def made_up(path: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        coingecko.fetch(Path(tmp), Path(tmp) / "raw", _MadeUpAnswers())
        return _copy(path, Path(tmp))
