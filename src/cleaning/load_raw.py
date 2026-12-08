"""Read raw yfinance CSVs into one long staging frame WITHOUT changing values."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.config import RAW, file_symbol

RAW_COLUMNS = {
    "Date": "raw_date", "Open": "open", "High": "high", "Low": "low", "Close": "close",
    "Adj Close": "adj_close", "Volume": "volume", "Dividends": "dividends",
    "Stock Splits": "stock_splits", "Capital Gains": "capital_gains",
}
NUMERIC = ["open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits", "capital_gains"]


def read_raw_prices(symbols: list[str], raw_dir: Path = RAW) -> pd.DataFrame:
    frames = []
    for sym in symbols:
        path = raw_dir / "prices" / f"{file_symbol(sym)}.csv"
        df = pd.read_csv(path, dtype=str)  # strings first: type validation is a cleaning step
        unknown = set(df.columns) - set(RAW_COLUMNS)
        if unknown:
            raise ValueError(f"{path.name}: unexpected columns {sorted(unknown)}")
        df = df.rename(columns=RAW_COLUMNS)
        for col in NUMERIC:
            if col not in df.columns:
                df[col] = "0" if col in ("dividends", "stock_splits", "capital_gains") else None
        df.insert(0, "symbol", sym)
        frames.append(df[["symbol", "raw_date"] + NUMERIC])
    return pd.concat(frames, ignore_index=True)


def read_risk_free(raw_dir: Path = RAW, series: str = "DTB3") -> pd.DataFrame:
    df = pd.read_csv(raw_dir / "risk_free" / f"{series}.csv", dtype=str)
    date_col = df.columns[0]  # 'observation_date' (FRED changed it from 'DATE' in 2024)
    return df.rename(columns={date_col: "raw_date", series: "rate_pct"})
