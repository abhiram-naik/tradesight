"""Run the whole TradeSight pipeline after the raw data has been downloaded.

    python -m src.pipeline            # clean -> analytics -> PostgreSQL -> SQL queries -> reconciliation
    python -m src.pipeline --no-db    # skip the database steps
"""
from __future__ import annotations

import sys

from src.cleaning import clean
from src.transformation import build_analytics


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    steps = [("clean", clean.main), ("analytics", build_analytics.main)]
    if "--no-db" not in argv:
        from src.analytics import reconcile
        from src.database import load, run_queries
        steps += [("load", load.main), ("queries", run_queries.main), ("reconcile", reconcile.main)]
    for name, fn in steps:
        print(f"== {name}")
        rc = fn()
        if rc:
            print(f"step {name} failed with exit code {rc}")
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
