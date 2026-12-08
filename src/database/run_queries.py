"""Run every query in sql/analytical_queries.sql and save results.

    python -m src.database.run_queries

Writes reports/sql_results/<id>_<name>.csv and prints row counts.
"""
from __future__ import annotations

import re

import pandas as pd

from src.config import REPORTS, ROOT
from src.database.db import connect

QUERY_FILE = ROOT / "sql" / "analytical_queries.sql"


def parse_queries(text: str) -> list[tuple[str, str, str]]:
    parts = re.split(r"^-- @query (\S+) (\S+)\s*$", text, flags=re.M)
    out = []
    for i in range(1, len(parts), 3):
        out.append((parts[i], parts[i + 1], parts[i + 2].strip()))
    return out


def run_all(url: str | None = None, out_dir=None) -> dict[str, pd.DataFrame]:
    out_dir = out_dir or REPORTS / "sql_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {}
    with connect(url) as conn, conn.cursor() as cur:
        cur.execute("SET search_path TO tradesight")
        for qid, name, sql in parse_queries(QUERY_FILE.read_text(encoding="utf-8")):
            cur.execute(sql)
            df = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
            df.to_csv(out_dir / f"{qid}_{name}.csv", index=False)
            res[qid] = df
    return res


def main() -> int:
    for qid, df in run_all().items():
        print(f"{qid}: {len(df):6d} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
