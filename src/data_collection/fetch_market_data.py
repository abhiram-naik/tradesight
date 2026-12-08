"""Download the raw TradeSight datasets and write an immutable, hashed snapshot.

Run once (needs internet access to Yahoo Finance, FRED and GitHub):

    python -m src.data_collection.fetch_market_data

Outputs
    data/raw/prices/<SYMBOL>.csv      daily OHLCV + Adj Close + dividends + splits, exactly as yfinance returned it
    data/raw/risk_free/DTB3.csv       FRED 3-month T-bill rate (public domain)
    data/external/sp500_constituents.csv  GICS sectors (CC BY-SA 4.0, pinned commit)
    data/raw/MANIFEST.json            retrieval time, library versions, row counts, SHA-256 per file

Nothing is cleaned here: raw files are the audit trail. Yahoo Finance data is for
personal/educational use and is NOT committed to the repository (see .gitignore).
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import EXTERNAL, RAW, file_symbol, load_settings

USER_AGENT = "Mozilla/5.0 (compatible; TradeSight research script)"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def http_get(url: str, dest: Path, attempts: int = 3) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                dest.write_bytes(resp.read())
            return
        except Exception as exc:  # noqa: BLE001 - retried then re-raised
            last = exc
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"download failed: {url}: {last}")


def fetch_prices(symbol: str, start: str, end: str, attempts: int = 4) -> pd.DataFrame:
    import yfinance as yf

    last = None
    for i in range(attempts):
        try:
            df = yf.Ticker(symbol).history(
                start=start, end=end, interval="1d",
                auto_adjust=False,  # keep raw Close AND Adj Close side by side
                actions=True,       # Dividends + Stock Splits columns
                repair=False,       # no silent repairs: issues are investigated in cleaning
                raise_errors=True,
            )
            if df.empty:
                raise RuntimeError("empty frame")
            return df
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"price download failed for {symbol}: {last}")


def main() -> int:
    s = load_settings()
    started = datetime.now(timezone.utc)
    files: dict[str, dict] = {}

    price_dir = RAW / "prices"
    price_dir.mkdir(parents=True, exist_ok=True)
    for sym in s.all_symbols:
        df = fetch_prices(sym, s.start, s.end_exclusive)
        df.index.name = "Date"
        out = price_dir / f"{file_symbol(sym)}.csv"
        df.to_csv(out)  # index written with its timezone offset, as received
        files[str(out.relative_to(RAW.parent.parent)).replace("\\", "/")] = {
            "symbol": sym, "rows": int(len(df)),
            "first_date": str(df.index.min().date()), "last_date": str(df.index.max().date()),
            "columns": list(df.columns),
        }
        print(f"{sym:6s} {len(df):5d} rows {df.index.min().date()} .. {df.index.max().date()}")
        time.sleep(0.5)  # be polite to the endpoint

    rf = RAW / "risk_free" / f"{s.source['risk_free_series']}.csv"
    http_get(s.source["risk_free_url"], rf)
    files[str(rf.relative_to(RAW.parent.parent)).replace("\\", "/")] = {
        "series": s.source["risk_free_series"], "rows": sum(1 for _ in open(rf)) - 1}

    cons = EXTERNAL / "sp500_constituents.csv"
    http_get(s.source["constituents_url"], cons)
    files[str(cons.relative_to(RAW.parent.parent)).replace("\\", "/")] = {
        "commit": s.source["constituents_commit"], "rows": sum(1 for _ in open(cons, encoding="utf-8")) - 1}

    for rel, meta in files.items():
        meta["sha256"] = sha256(RAW.parent.parent / rel)

    import yfinance
    manifest = {
        "retrieved_at_utc": started.isoformat(timespec="seconds"),
        "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period": {"start": s.start, "end_exclusive": s.end_exclusive},
        "yfinance_version": yfinance.__version__,
        "pandas_version": pd.__version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "yfinance_call": "Ticker(sym).history(interval='1d', auto_adjust=False, actions=True, repair=False)",
        "files": files,
    }
    (RAW / "MANIFEST.json").write_text(json.dumps(manifest, indent=2))
    print(f"wrote {len(files)} files + data/raw/MANIFEST.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
