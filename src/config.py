"""Load config/settings.toml and expose project paths."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Overridable so tests can run the whole pipeline on a fixture in a temp folder.
DATA = Path(os.environ.get("TRADESIGHT_DATA_DIR", ROOT / "data"))
RAW = DATA / "raw"
STAGING = DATA / "staging"
PROCESSED = DATA / "processed"
EXTERNAL = DATA / "external"
REPORTS = Path(os.environ.get("TRADESIGHT_REPORTS_DIR", ROOT / "reports"))
TABLES = REPORTS / "tables"
FIGURES = REPORTS / "figures"


def file_symbol(symbol: str) -> str:
    """Filesystem-safe name for a ticker (^GSPC -> GSPC)."""
    return symbol.replace("^", "").replace(".", "-")


@dataclass(frozen=True)
class Settings:
    raw: dict

    @property
    def stocks(self) -> list[str]:
        return list(self.raw["universe"]["stocks"])

    @property
    def benchmarks(self) -> list[dict]:
        return list(self.raw["benchmarks"])

    @property
    def benchmark_symbols(self) -> list[str]:
        return [b["symbol"] for b in self.benchmarks]

    @property
    def all_symbols(self) -> list[str]:
        return self.stocks + self.benchmark_symbols

    @property
    def start(self) -> str:
        return self.raw["period"]["start"]

    @property
    def end_exclusive(self) -> str:
        return self.raw["period"]["end_exclusive"]

    @property
    def trading_days(self) -> int:
        return int(self.raw["conventions"]["trading_days_per_year"])

    @property
    def var_confidence(self) -> float:
        return float(self.raw["conventions"]["var_confidence"])

    @property
    def primary_benchmark(self) -> str:
        return self.raw["conventions"]["primary_benchmark"]

    @property
    def portfolio(self) -> dict:
        return dict(self.raw["portfolio"])

    @property
    def source(self) -> dict:
        return dict(self.raw["source"])


@lru_cache(maxsize=1)
def load_settings(path: str | None = None) -> Settings:
    p = Path(path or os.environ.get("TRADESIGHT_SETTINGS", ROOT / "config" / "settings.toml"))
    with open(p, "rb") as fh:
        return Settings(tomllib.load(fh))
