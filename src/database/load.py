"""Create the schema and bulk-load processed data into PostgreSQL with COPY.

    python -m src.database.load            # uses DATABASE_URL
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

from src.config import PROCESSED, ROOT, TABLES, load_settings
from src.database.db import connect, run_sql_file

SQL = ROOT / "sql"


def copy_df(cur, table: str, df: pd.DataFrame) -> int:
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N", date_format="%Y-%m-%d", float_format="%.17g")
    buf.seek(0)
    cols = ", ".join(df.columns)
    with cur.copy(f"COPY tradesight.{table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '\\N')") as cp:
        cp.write(buf.read())
    return len(df)


def load_all(processed: Path = PROCESSED, url: str | None = None, settings=None, tables: Path = TABLES) -> dict:
    s = settings or load_settings()
    rd = lambda n: pd.read_csv(processed / n)  # noqa: E731
    stocks = rd("stocks.csv")
    prices = rd("prices_daily.csv")
    cal = rd("calendar.csv")
    rf = rd("risk_free_daily.csv")
    rets = rd("returns_daily.csv")
    counts = {}
    with connect(url) as conn:
        run_sql_file(conn, SQL / "schema.sql")
        with conn.cursor() as cur:
            sectors = sorted(stocks.loc[stocks.asset_type == "stock", "sector"].unique())
            counts["sectors"] = copy_df(cur, "sectors", pd.DataFrame({"sector_name": sectors}))
            cur.execute("SELECT sector_name, sector_id FROM tradesight.sectors")
            sid = dict(cur.fetchall())
            st = stocks.copy()
            st["sector_id"] = st["sector"].map(sid).astype("Int64")
            counts["stocks"] = copy_df(cur, "stocks", st[["symbol", "company_name", "sector_id", "sub_industry",
                                                         "headquarters", "asset_type"]])
            bm = pd.DataFrame([{"symbol": b["symbol"], "description": b["name"], "return_kind": b["kind"],
                                "is_primary": b["symbol"] == s.primary_benchmark} for b in s.benchmarks])
            counts["benchmarks"] = copy_df(cur, "benchmarks", bm)
            cal_cols = ["trade_date", "trading_day_index", "year", "quarter", "month", "year_month", "year_quarter",
                        "weekday", "iso_week", "is_month_end", "is_month_start", "is_quarter_start",
                        "calendar_days_since_prev"]
            c2 = cal[cal_cols].copy()
            c2["calendar_days_since_prev"] = c2["calendar_days_since_prev"].astype("Int64")
            counts["trading_calendar"] = copy_df(cur, "trading_calendar", c2)
            p = prices.copy()
            p["volume"] = p["volume"].round().astype("int64")
            p["quality_flags"] = p["quality_flags"].astype(object).fillna("").astype(str)
            counts["daily_prices"] = copy_df(cur, "daily_prices", p[["symbol", "trade_date", "open", "high", "low", "close",
                                                                    "adj_close", "volume", "quality_flags"]])
            acts = []
            for col, kind in (("dividends", "dividend"), ("stock_splits", "split"), ("capital_gains", "capital_gain")):
                if col in prices:
                    a = prices.loc[prices[col].fillna(0) > 0, ["symbol", "trade_date", col]].rename(
                        columns={"trade_date": "action_date", col: "value"})
                    a["action_type"] = kind
                    acts.append(a)
            counts["corporate_actions"] = copy_df(cur, "corporate_actions",
                                                  pd.concat(acts)[["symbol", "action_date", "action_type", "value"]])
            counts["risk_free_rates"] = copy_df(cur, "risk_free_rates",
                                                rf[["trade_date", "rate_pct", "rf_daily", "rate_carried_forward"]])
            counts["daily_returns"] = copy_df(cur, "daily_returns",
                                              rets[["symbol", "trade_date", "ret_total", "ret_price", "log_ret_total"]])
            pc = s.portfolio
            pf = pd.DataFrame([
                {"portfolio_id": "quarterly", "description": "Equal-weight, rebalanced on the first trading day of each quarter (hypothetical)",
                 "initial_cash": pc["initial_cash"], "commission_usd": pc["commission_per_trade"], "is_hypothetical": True},
                {"portfolio_id": "buy_and_hold", "description": "Equal-weight on day one, never rebalanced (hypothetical)",
                 "initial_cash": pc["initial_cash"], "commission_usd": pc["commission_per_trade"], "is_hypothetical": True}])
            counts["portfolios"] = copy_df(cur, "portfolios", pf)
            if (processed / "portfolio_values_daily.csv").exists():
                tx = pd.read_csv(tables / "portfolio_transactions.csv")
                tx = tx.rename(columns={"portfolio": "portfolio_id"})
                counts["portfolio_transactions"] = copy_df(cur, "portfolio_transactions", tx[[
                    "portfolio_id", "transaction_id", "trade_date", "symbol", "side", "shares", "price", "gross_amount",
                    "commission", "cash_after"]])
                h = rd("portfolio_holdings_daily.csv").rename(columns={"portfolio": "portfolio_id"})
                h["shares"] = h["shares"].round().astype("int64")
                counts["portfolio_holdings"] = copy_df(cur, "portfolio_holdings", h[[
                    "portfolio_id", "trade_date", "symbol", "shares", "close", "market_value", "weight"]])
                v = rd("portfolio_values_daily.csv").rename(columns={"portfolio": "portfolio_id"})
                counts["portfolio_values"] = copy_df(cur, "portfolio_values", v[[
                    "portfolio_id", "trade_date", "holdings_value", "cash", "total_value", "dividends_received", "fees",
                    "is_rebalance", "daily_return"]])
        run_sql_file(conn, SQL / "views.sql")
        conn.commit()
    return counts


def main() -> int:
    counts = load_all()
    for k, v in counts.items():
        print(f"{k:24s} {v:>8d} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
