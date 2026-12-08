"""Raw -> staging -> cleaned datasets, with a written data-quality report.

    python -m src.cleaning.clean

Layers
    data/raw/        exactly as downloaded (never modified)
    data/staging/    typed + standardised, every row kept, quality flags added
    data/processed/  analysis-ready tables (prices, returns, calendar, risk-free, stocks)

Treatment rules (also in reports/methodology.md):
    * unparseable dates or non-numeric prices -> row excluded, listed in the report
    * exact duplicate (symbol, date) rows -> one kept; conflicting duplicates -> pipeline fails
    * OHLC rule violations -> kept and flagged (prices are as published by the source)
    * non-positive / missing Adj Close -> excluded from return calculations
    * extreme moves -> kept, flagged and explained in the report (never deleted)
    * a daily return is only computed when the symbol also traded on the previous
      trading day of the reference calendar (no multi-day gaps disguised as 1 day)
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.analytics.metrics import rf_annual_to_daily
from src.cleaning import quality as q
from src.cleaning.load_raw import read_raw_prices, read_risk_free
from src.config import EXTERNAL, PROCESSED, RAW, STAGING, TABLES, load_settings

CALENDAR_SYMBOL = "SPY"  # NYSE-listed ETF that trades every exchange session


def stage_prices(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    log: dict = {}
    df = raw.copy()
    df["trade_date"] = q.parse_dates(df["raw_date"])
    bad_dates = df[df["trade_date"].isna()]
    log["unparseable_dates"] = bad_dates[["symbol", "raw_date"]]
    df = df[df["trade_date"].notna()]

    df, bad_num = q.coerce_numeric(df)
    log["non_numeric_values"] = bad_num

    dups = q.duplicate_rows(df)
    if len(dups):
        conflicting = dups.groupby(["symbol", "trade_date"])[["open", "high", "low", "close", "adj_close", "volume"]] \
            .nunique().gt(1).any(axis=1)
        if conflicting.any():
            raise ValueError(f"conflicting duplicate rows: {conflicting[conflicting].index.tolist()[:5]}")
    log["duplicates"] = dups
    df = df.drop_duplicates(["symbol", "trade_date"], keep="first")

    df = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    for c in ("dividends", "stock_splits", "capital_gains"):
        df[c] = df[c].fillna(0.0)
    viol = q.price_rule_violations(df)
    log["price_rule_violations"] = viol
    flags = viol.groupby(["symbol", "trade_date"])["rule"].agg(lambda s: ";".join(sorted(set(s))))
    df = df.merge(flags.rename("quality_flags").reset_index(), on=["symbol", "trade_date"], how="left")
    df["quality_flags"] = df["quality_flags"].fillna("")
    df["usable_for_returns"] = df["adj_close"].gt(0) & df["adj_close"].notna()
    return df.drop(columns=["raw_date"]), log


def build_calendar(staged: pd.DataFrame) -> pd.DataFrame:
    d = pd.DatetimeIndex(sorted(staged.loc[staged["symbol"] == CALENDAR_SYMBOL, "trade_date"].unique()))
    cal = pd.DataFrame({"trade_date": d})
    cal["trading_day_index"] = np.arange(1, len(cal) + 1)
    cal["year"] = cal["trade_date"].dt.year
    cal["quarter"] = cal["trade_date"].dt.quarter
    cal["month"] = cal["trade_date"].dt.month
    cal["year_month"] = cal["trade_date"].dt.strftime("%Y-%m")
    cal["year_quarter"] = cal["year"].astype(str) + "-Q" + cal["quarter"].astype(str)
    cal["weekday"] = cal["trade_date"].dt.day_name()
    cal["iso_week"] = cal["trade_date"].dt.isocalendar().week.astype(int)
    ym = cal["year_month"]
    cal["is_month_end"] = ym.ne(ym.shift(-1))
    cal["is_month_start"] = ym.ne(ym.shift(1))
    yq = cal["year_quarter"]
    cal["is_quarter_start"] = yq.ne(yq.shift(1))
    cal["calendar_days_since_prev"] = cal["trade_date"].diff().dt.days
    return cal


def build_returns(prices: pd.DataFrame, cal: pd.DataFrame) -> pd.DataFrame:
    out = []
    days = pd.DatetimeIndex(cal["trade_date"])
    for sym, g in prices.groupby("symbol"):
        g = g[g["usable_for_returns"]].set_index("trade_date").reindex(days)  # gaps stay NaN
        ret_total = g["adj_close"] / g["adj_close"].shift(1) - 1
        ret_price = g["close"] / g["close"].shift(1) - 1
        f = pd.DataFrame({"symbol": sym, "trade_date": days, "ret_total": ret_total.to_numpy(),
                          "ret_price": ret_price.to_numpy()}).dropna(subset=["ret_total"])
        out.append(f)
    r = pd.concat(out, ignore_index=True)
    r["log_ret_total"] = np.log1p(r["ret_total"])
    return r


def build_risk_free(raw_rf: pd.DataFrame, cal: pd.DataFrame, trading_days: int) -> tuple[pd.DataFrame, dict]:
    rf = raw_rf.copy()
    rf["obs_date"] = pd.to_datetime(rf["raw_date"], errors="coerce")
    rf["rate_pct"] = pd.to_numeric(rf["rate_pct"].replace(".", np.nan), errors="coerce")  # FRED uses '.' for holidays
    missing_obs = int(rf["rate_pct"].isna().sum())
    rf = rf.dropna(subset=["obs_date", "rate_pct"]).sort_values("obs_date")
    # As-of join: each trading day takes the most recent PUBLISHED rate on or before it (no look-ahead).
    m = pd.merge_asof(cal[["trade_date"]], rf[["obs_date", "rate_pct"]], left_on="trade_date",
                      right_on="obs_date", direction="backward")
    m["rate_carried_forward"] = m["obs_date"] != m["trade_date"]
    m["rf_daily"] = rf_annual_to_daily(m["rate_pct"], trading_days)
    info = {"fred_missing_observations": missing_obs,
            "trading_days_using_previous_rate": int(m["rate_carried_forward"].sum())}
    if m["rate_pct"].isna().any():
        raise ValueError("risk-free rate missing at the start of the period")
    return m.drop(columns=["obs_date"]), info


def build_stocks(settings) -> pd.DataFrame:
    cons = pd.read_csv(EXTERNAL / "sp500_constituents.csv")
    cons = cons.rename(columns={"Symbol": "symbol", "Security": "company_name", "GICS Sector": "sector",
                                "GICS Sub-Industry": "sub_industry", "Headquarters Location": "headquarters"})
    st = pd.DataFrame({"symbol": settings.stocks})
    st = st.merge(cons[["symbol", "company_name", "sector", "sub_industry", "headquarters"]], on="symbol", how="left")
    if st["sector"].isna().any():
        raise ValueError(f"no sector for {st.loc[st['sector'].isna(), 'symbol'].tolist()}")
    st["asset_type"] = "stock"
    bm = pd.DataFrame([{"symbol": b["symbol"], "company_name": b["name"], "sector": "Benchmark",
                        "sub_industry": b["kind"], "headquarters": None, "asset_type": "benchmark"}
                       for b in settings.benchmarks])
    return pd.concat([st, bm], ignore_index=True)


def write_report(log: dict, staged: pd.DataFrame, cal: pd.DataFrame, rf_info: dict, manifest: dict) -> None:
    TABLES.mkdir(parents=True, exist_ok=True)
    stats = q.series_stats(staged)
    miss = q.missing_summary(staged)
    gaps = q.calendar_gaps(staged, pd.DatetimeIndex(cal["trade_date"]))
    moves = q.extreme_moves(staged)
    splits = q.split_continuity(staged)
    consist = q.adj_close_dividend_consistency(staged)
    zero_vol = q.zero_volume_days(staged)
    for name, frame in {"dq_series_stats": stats, "dq_missing_values": miss, "dq_calendar_gaps": gaps,
                        "dq_extreme_moves": moves, "dq_splits": splits, "dq_adjclose_vs_dividends": consist,
                        "dq_price_rule_violations": log["price_rule_violations"],
                        "dq_zero_volume_days": zero_vol}.items():
        frame.to_csv(TABLES / f"{name}.csv", index=False, float_format="%.10g")

    def md(df: pd.DataFrame, n: int = 60) -> str:
        if df.empty:
            return "_none_\n"
        df = df.copy()
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d")
        return df.head(n).to_markdown(index=False, floatfmt=".6g") + ("\n" if len(df) <= n else f"\n\n…{len(df) - n} more rows in the CSV.\n")

    lines = [
        "# Data quality report", "",
        "Generated by `python -m src.cleaning.clean` from the raw snapshot in `data/raw/`.",
        f"Raw snapshot retrieved {manifest.get('retrieved_at_utc', 'n/a')} UTC with yfinance {manifest.get('yfinance_version', 'n/a')}.", "",
        "## Coverage", md(stats, 40),
        f"Reference trading calendar: {len(cal)} sessions from {cal['trade_date'].min().date()} to {cal['trade_date'].max().date()} (taken from {CALENDAR_SYMBOL}).", "",
        "## Missing values (per symbol, after type parsing)", md(miss, 40),
        "## Unparseable dates", md(log["unparseable_dates"]),
        "## Non-numeric values", md(log["non_numeric_values"]),
        f"## Duplicate (symbol, date) rows\n\n{len(log['duplicates'])} duplicate rows found.\n",
        "## OHLC rule violations (kept, flagged)", md(log["price_rule_violations"]),
        "## Zero-volume days", md(zero_vol),
        "## Trading days missing from a symbol's history", md(gaps),
        "## Stock splits: is Close already split-adjusted?",
        "Yahoo's `Close` is adjusted retroactively for splits. If a split were NOT adjusted, the Close would jump by roughly the split ratio on the split date.", "",
        md(splits),
        "## Adj Close vs independent total-return rebuild",
        "Rebuilt total return = (Close_t + Dividend_t) / Close_{t-1} - 1. A difference above 1 basis point shows where Yahoo's Adj Close does something other than a plain cash-dividend adjustment.", "",
        md(consist, 40),
        "## Extreme daily moves (|return| >= 10% or >= 6 sigma vs previous 60 days)",
        "These rows are KEPT. Each one is investigated in `reports/methodology.md`.", "",
        md(moves, 80),
        "## Risk-free rate",
        f"FRED DTB3 days with no published value ('.'): {rf_info['fred_missing_observations']}. "
        f"Trading days that use the most recent earlier published rate: {rf_info['trading_days_using_previous_rate']}.", "",
    ]
    (REPORTS_DIR / "data_quality_report.md").write_text("\n".join(lines), encoding="utf-8")


REPORTS_DIR = TABLES.parent


def main() -> int:
    s = load_settings()
    manifest = json.loads((RAW / "MANIFEST.json").read_text()) if (RAW / "MANIFEST.json").exists() else {}
    raw = read_raw_prices(s.all_symbols)
    staged, log = stage_prices(raw)
    STAGING.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    staged.to_csv(STAGING / "prices_staged.csv", index=False, date_format="%Y-%m-%d")

    cal = build_calendar(staged)
    rf, rf_info = build_risk_free(read_risk_free(series=s.source["risk_free_series"]), cal, s.trading_days)
    prices = staged[staged["trade_date"].isin(cal["trade_date"])]
    rets = build_returns(prices, cal)
    stocks = build_stocks(s)

    prices.to_csv(PROCESSED / "prices_daily.csv", index=False, date_format="%Y-%m-%d", float_format="%.10g")
    rets.to_csv(PROCESSED / "returns_daily.csv", index=False, date_format="%Y-%m-%d", float_format="%.12g")
    cal.to_csv(PROCESSED / "calendar.csv", index=False, date_format="%Y-%m-%d")
    rf.to_csv(PROCESSED / "risk_free_daily.csv", index=False, date_format="%Y-%m-%d", float_format="%.12g")
    stocks.to_csv(PROCESSED / "stocks.csv", index=False)
    write_report(log, staged, cal, rf_info, manifest)
    print(f"staged {len(staged)} rows; processed {len(prices)} price rows, {len(rets)} returns, {len(cal)} sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
