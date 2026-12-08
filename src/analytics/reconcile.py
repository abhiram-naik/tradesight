"""Python vs SQL reconciliation.

    python -m src.analytics.reconcile

Every headline metric is computed twice: in Python (reports/tables/*.csv) and
independently in PostgreSQL views that start again from daily_prices.adj_close.
This script compares them and writes reports/tables/reconciliation_python_vs_sql.csv
and the Python/SQL section of reports/reconciliation.md. It exits non-zero if any
difference exceeds the tolerance.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import PROCESSED, REPORTS, TABLES
from src.database.db import connect

# |python - sql| <= ATOL + RTOL * |python|. Prices are stored as NUMERIC(14,6) in
# PostgreSQL and exported to CSV with 10 significant digits, so price-level
# quantities (moving averages) can differ at the 1e-8 level purely from rounding.
ATOL = 1e-7
RTOL = 1e-7
METRICS = ["trading_days", "total_return", "annualized_return", "avg_daily_return", "daily_volatility",
           "annualized_volatility", "sharpe_ratio", "max_drawdown", "beta_vs_spy", "var_95_1d"]


def fetch(conn, sql: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def compare(py: pd.DataFrame, sql: pd.DataFrame, keys: list[str], cols: list[str], check: str) -> pd.DataFrame:
    m = py[keys + cols].merge(sql[keys + cols], on=keys, how="outer", suffixes=("_python", "_sql"), indicator=True)
    rows = []
    for c in cols:
        a = pd.to_numeric(m[f"{c}_python"], errors="coerce").astype(float)
        b = pd.to_numeric(m[f"{c}_sql"], errors="coerce").astype(float)
        both_nan = a.isna() & b.isna()
        diff = (a - b).abs().where(~both_nan, 0.0)
        limit = ATOL + RTOL * a.abs().fillna(0.0)
        rows.append({"check": check, "metric": c, "rows_compared": int(len(m)),
                     "rows_missing_one_side": int((m["_merge"] != "both").sum()),
                     "max_abs_diff": float(diff.max()) if len(diff) else 0.0,
                     "max_rel_diff": float((diff / a.abs().replace(0, np.nan)).max()) if len(diff) else 0.0,
                     "passed": bool((m["_merge"] == "both").all() and (diff.fillna(np.inf) <= limit).all())})
    return pd.DataFrame(rows)


def run(url: str | None = None, tables=TABLES, processed=PROCESSED) -> pd.DataFrame:
    results = []
    with connect(url) as conn:
        # 1 daily returns
        py = pd.read_csv(processed / "returns_daily.csv")
        sq = fetch(conn, "SELECT symbol, trade_date::text AS trade_date, ret_total, ret_price FROM tradesight.v_returns_clean")
        results.append(compare(py, sq, ["symbol", "trade_date"], ["ret_total", "ret_price"], "daily returns"))
        # 2 full-period risk metrics
        py = pd.read_csv(tables / "stock_metrics.csv")
        sq = fetch(conn, "SELECT * FROM tradesight.v_stock_risk_metrics")
        results.append(compare(py, sq, ["symbol"], METRICS, "stock risk metrics"))
        # 3 monthly returns
        py = pd.read_csv(tables / "monthly_returns.csv").rename(columns={"return": "monthly_return"})
        sq = fetch(conn, "SELECT symbol, year_month, monthly_return FROM tradesight.v_monthly_returns")
        results.append(compare(py, sq, ["symbol", "year_month"], ["monthly_return"], "monthly returns"))
        # 4 sector daily returns
        py = pd.read_csv(processed / "sector_returns_daily.csv")
        sq = fetch(conn, "SELECT sector, trade_date::text AS trade_date, ret_total, n_stocks FROM tradesight.v_sector_daily_returns")
        results.append(compare(py, sq, ["sector", "trade_date"], ["ret_total", "n_stocks"], "sector daily returns"))
        # 5 volume z-scores
        py = pd.read_csv(processed / "daily_technicals.csv")[["symbol", "trade_date", "volume_z_60d", "sma_20", "sma_50", "sma_200", "rolling_252d_return"]]
        sq = fetch(conn, "SELECT symbol, trade_date::text AS trade_date, volume_z_60d FROM tradesight.v_volume_zscores")
        results.append(compare(py, sq, ["symbol", "trade_date"], ["volume_z_60d"], "volume z-scores (60d)"))
        sq = fetch(conn, "SELECT symbol, trade_date::text AS trade_date, sma_20, sma_50, sma_200, rolling_252d_return FROM tradesight.v_prices_enriched")
        results.append(compare(py, sq, ["symbol", "trade_date"], ["sma_20", "sma_50", "sma_200", "rolling_252d_return"], "moving averages"))
        # 6 portfolio daily return recomputed from stored values
        py = pd.read_csv(processed / "portfolio_values_daily.csv").rename(columns={"portfolio": "portfolio_id"})
        sq = fetch(conn, "SELECT portfolio_id, trade_date::text AS trade_date, daily_return_sql AS daily_return FROM tradesight.v_portfolio_returns_sql")
        results.append(compare(py, sq, ["portfolio_id", "trade_date"], ["daily_return"], "portfolio daily returns"))
    out = pd.concat(results, ignore_index=True)
    out.to_csv(tables / "reconciliation_python_vs_sql.csv", index=False, float_format="%.3e")
    return out


def main() -> int:
    out = run()
    lines = ["# Python vs SQL reconciliation", "",
             f"Tolerance: |python - sql| <= {ATOL:g} + {RTOL:g} x |python|. Python reads the processed CSVs; SQL recomputes from "
             "`daily_prices.adj_close` inside PostgreSQL (`sql/views.sql`).", "",
             out.to_markdown(index=False, floatfmt=".2e"), ""]
    (REPORTS / "reconciliation_python_sql.md").write_text("\n".join(lines), encoding="utf-8")
    print(out.to_string(index=False))
    return 0 if out["passed"].all() else 1


if __name__ == "__main__":
    raise SystemExit(main())
