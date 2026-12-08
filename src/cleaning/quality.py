"""Data-quality checks. Every check RETURNS findings; nothing is deleted here."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.cleaning.load_raw import NUMERIC


def parse_dates(raw: pd.Series) -> pd.Series:
    """'2016-01-04 00:00:00-05:00' -> 2016-01-04 (exchange-local trading date).

    yfinance stamps daily bars at midnight exchange time, so the first 10
    characters ARE the trading date; converting to UTC first would be wrong.
    """
    return pd.to_datetime(raw.str.slice(0, 10), format="%Y-%m-%d", errors="coerce")


def coerce_numeric(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Convert numeric columns; report values that were present but not numeric."""
    out = df.copy()
    issues = []
    for col in NUMERIC:
        before = out[col]
        conv = pd.to_numeric(before, errors="coerce")
        bad = before.notna() & before.astype(str).str.strip().ne("") & conv.isna()
        if bad.any():
            issues.append(pd.DataFrame({"symbol": out.loc[bad, "symbol"], "raw_date": out.loc[bad, "raw_date"],
                                        "column": col, "raw_value": before[bad]}))
        out[col] = conv.astype(float)
    rep = pd.concat(issues, ignore_index=True) if issues else pd.DataFrame(columns=["symbol", "raw_date", "column", "raw_value"])
    return out, rep


def missing_summary(df: pd.DataFrame) -> pd.DataFrame:
    cols = ["trade_date", "open", "high", "low", "close", "adj_close", "volume"]
    g = df.groupby("symbol")[cols].apply(lambda x: x.isna().sum())
    g["rows"] = df.groupby("symbol").size()
    return g.reset_index()


def duplicate_rows(df: pd.DataFrame) -> pd.DataFrame:
    return df[df.duplicated(["symbol", "trade_date"], keep=False)].sort_values(["symbol", "trade_date"])


def price_rule_violations(df: pd.DataFrame) -> pd.DataFrame:
    """OHLC sanity rules. Tolerance 1e-6 relative to avoid float-rounding false alarms."""
    tol = 1e-6
    p = df
    rules = {
        "non_positive_price": (p[["open", "high", "low", "close", "adj_close"]] <= 0).any(axis=1),
        "high_below_low": p["high"] < p["low"] * (1 - tol),
        "high_below_open_or_close": p["high"] < p[["open", "close"]].max(axis=1) * (1 - tol),
        "low_above_open_or_close": p["low"] > p[["open", "close"]].min(axis=1) * (1 + tol),
        "negative_volume": p["volume"] < 0,
        "adj_close_above_close": p["adj_close"] > p["close"] * (1 + 1e-4),
    }
    rows = []
    for name, mask in rules.items():
        mask = mask.fillna(False)
        if mask.any():
            sub = p.loc[mask, ["symbol", "trade_date", "open", "high", "low", "close", "adj_close", "volume"]].copy()
            sub.insert(2, "rule", name)
            rows.append(sub)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["symbol", "trade_date", "rule", "open", "high", "low", "close", "adj_close", "volume"])


def zero_volume_days(df: pd.DataFrame) -> pd.DataFrame:
    return df.loc[df["volume"] == 0, ["symbol", "trade_date", "close", "volume"]]


def calendar_gaps(df: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """Trading days (from the reference calendar) on which a symbol has no row,
    after that symbol's first and before its last observation."""
    out = []
    for sym, g in df.groupby("symbol"):
        d = pd.DatetimeIndex(g["trade_date"])
        cal = calendar[(calendar >= d.min()) & (calendar <= d.max())]
        miss = cal.difference(d)
        extra = d.difference(calendar)
        out += [{"symbol": sym, "trade_date": x, "issue": "missing_trading_day"} for x in miss]
        out += [{"symbol": sym, "trade_date": x, "issue": "date_not_in_reference_calendar"} for x in extra]
    return pd.DataFrame(out, columns=["symbol", "trade_date", "issue"])


def extreme_moves(df: pd.DataFrame, abs_threshold: float = 0.10, z_threshold: float = 6.0,
                  window: int = 60) -> pd.DataFrame:
    """Flag large daily total-return moves for INVESTIGATION (not removal).

    Flag if |r| >= 10 % or |r| is >= 6 standard deviations of the previous 60 days.
    Also compares the Adj Close move to the raw Close move so split/dividend
    artefacts can be told apart from genuine market moves.
    """
    rows = []
    for sym, g in df.sort_values("trade_date").groupby("symbol"):
        g = g.set_index("trade_date")
        r = g["adj_close"] / g["adj_close"].shift(1) - 1
        rc = g["close"] / g["close"].shift(1) - 1
        sd = r.shift(1).rolling(window, min_periods=window).std(ddof=1)
        z = r / sd
        mask = (r.abs() >= abs_threshold) | (z.abs() >= z_threshold)
        for d in r.index[mask.fillna(False)]:
            rows.append({"symbol": sym, "trade_date": d, "adj_return": r[d], "close_return": rc[d],
                         "z_vs_prev_60d": z[d], "dividend": g.at[d, "dividends"], "split": g.at[d, "stock_splits"]})
    return pd.DataFrame(rows, columns=["symbol", "trade_date", "adj_return", "close_return", "z_vs_prev_60d",
                                       "dividend", "split"])


def split_continuity(df: pd.DataFrame) -> pd.DataFrame:
    """On split dates the (already split-adjusted) Close should NOT jump by the split ratio.
    Returns each split with the Close move that day so a non-adjusted split would stand out."""
    rows = []
    for sym, g in df.sort_values("trade_date").groupby("symbol"):
        g = g.reset_index(drop=True)
        for i in g.index[g["stock_splits"].fillna(0) > 0]:
            if i == 0:
                continue
            ratio = g.at[i, "stock_splits"]
            move = g.at[i, "close"] / g.at[i - 1, "close"] - 1
            rows.append({"symbol": sym, "trade_date": g.at[i, "trade_date"], "split_ratio": ratio,
                         "close_return": move,
                         "looks_unadjusted": bool(abs((1 + move) * ratio - 1) < 0.25 and ratio >= 1.5)})
    return pd.DataFrame(rows, columns=["symbol", "trade_date", "split_ratio", "close_return", "looks_unadjusted"])


def adj_close_dividend_consistency(df: pd.DataFrame) -> pd.DataFrame:
    """Check Yahoo's Adj Close against an independent total-return rebuild.

    Total return from raw data: (Close_t + Div_t) / Close_{t-1} - 1  (dividend on ex-date)
    Total return from Adj Close: AdjClose_t / AdjClose_{t-1} - 1
    Returns per-symbol max and mean absolute difference. Large gaps reveal
    corporate actions (e.g. spin-offs) that Adj Close treats differently.
    """
    rows = []
    for sym, g in df.sort_values("trade_date").groupby("symbol"):
        g = g.set_index("trade_date")
        r_adj = g["adj_close"] / g["adj_close"].shift(1) - 1
        r_rebuild = (g["close"] + g["dividends"].fillna(0)) / g["close"].shift(1) - 1
        diff = (r_adj - r_rebuild).abs().dropna()
        worst = diff.idxmax() if len(diff) else None
        rows.append({"symbol": sym, "days": len(diff), "mean_abs_diff": diff.mean(), "max_abs_diff": diff.max(),
                     "max_diff_date": worst, "days_diff_gt_1bp": int((diff > 1e-4).sum())})
    return pd.DataFrame(rows)


def series_stats(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("symbol")
    return pd.DataFrame({
        "rows": g.size(), "first_date": g["trade_date"].min(), "last_date": g["trade_date"].max(),
        "min_close": g["close"].min(), "max_close": g["close"].max(),
        "dividend_events": g["dividends"].apply(lambda s: int((s > 0).sum())),
        "split_events": g["stock_splits"].apply(lambda s: int((s > 0).sum())),
        "zero_volume_days": g["volume"].apply(lambda s: int((s == 0).sum())),
    }).reset_index()


def describe_numeric(df: pd.DataFrame) -> pd.DataFrame:
    return df[["open", "high", "low", "close", "adj_close", "volume"]].describe().T


__all__ = [n for n in dir() if not n.startswith("_") and n not in {"np", "pd", "annotations", "NUMERIC"}]
