"""Build a small, deterministic, SYNTHETIC market-data fixture in raw yfinance format.

The fixture is NOT market data and is never used for any reported result. It
exists so the whole pipeline (cleaning -> analytics -> PostgreSQL -> reconciliation)
can be tested in CI without internet access. It deliberately contains the data
problems the cleaning step must handle: a duplicate row, a missing trading day,
an OHLC violation, a dividend, a 2:1 split (already split-adjusted, as Yahoo
delivers it) and a large one-day move.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SYMBOLS = {"AAA": "Information Technology", "BBB": "Information Technology",
           "CCC": "Utilities", "DDD": "Utilities"}
BENCH = ["SPY", "^GSPC"]
SETTINGS = """
[period]
start = "2023-01-01"
end_exclusive = "2024-04-01"
[source]
yfinance_version = "fixture"
constituents_url = "n/a"
constituents_commit = "fixture"
risk_free_series = "DTB3"
risk_free_url = "n/a"
[universe]
stocks = ["AAA", "BBB", "CCC", "DDD"]
[[benchmarks]]
symbol = "SPY"
name = "Fixture total-return benchmark"
kind = "total_return"
[[benchmarks]]
symbol = "^GSPC"
name = "Fixture price index"
kind = "price_return"
[conventions]
trading_days_per_year = 252
var_confidence = 0.95
primary_benchmark = "SPY"
[portfolio]
initial_cash = 100000.0
commission_per_trade = 1.0
rebalance = "quarterly"
"""


def build(root: Path) -> Path:
    rng = np.random.default_rng(20240101)
    days = pd.bdate_range("2023-01-03", "2024-03-28")
    days = days[~days.isin(pd.to_datetime(["2023-01-16", "2023-05-29", "2023-07-04", "2023-12-25"]))]
    raw = root / "data" / "raw" / "prices"
    raw.mkdir(parents=True, exist_ok=True)
    mkt = rng.normal(0.0004, 0.01, len(days))
    for i, sym in enumerate(list(SYMBOLS) + BENCH):
        beta = 1.0 if sym in BENCH else 0.6 + 0.3 * i
        r = beta * mkt + (0 if sym in BENCH else rng.normal(0, 0.012, len(days)))
        if sym == "BBB":
            r[150] = -0.22                       # large one-day move (kept, flagged)
        close = 50 * (1 + i) * np.cumprod(1 + r)
        div = np.zeros(len(days))
        if sym in ("CCC", "SPY"):
            div[[60, 120, 180, 240]] = close[[59, 119, 179, 239]] * 0.008
        tr = (close + div) / np.r_[close[0], close[:-1]]
        tr[0] = 1.0
        adj_factor = np.cumprod(tr) / (close / close[0])   # adj = close * cumulative dividend factor
        adj = close * adj_factor / adj_factor[-1]
        openp = close * (1 + rng.normal(0, 0.003, len(days)))
        high = np.maximum(openp, close) * (1 + np.abs(rng.normal(0, 0.004, len(days))))
        low = np.minimum(openp, close) * (1 - np.abs(rng.normal(0, 0.004, len(days))))
        vol = rng.integers(1_000_000, 3_000_000, len(days)).astype(float)
        vol[200] *= 8                              # volume spike
        splits = np.zeros(len(days))
        if sym == "AAA":
            splits[100] = 2.0                      # already adjusted -> no price jump
        df = pd.DataFrame({"Date": [f"{d.date()} 00:00:00-05:00" for d in days], "Open": openp, "High": high,
                           "Low": low, "Close": close, "Adj Close": adj, "Volume": vol, "Dividends": div,
                           "Stock Splits": splits})
        if sym == "DDD":
            df.loc[10, "High"] = df.loc[10, "Low"] * 0.99           # OHLC violation (flagged)
            df = pd.concat([df, df.iloc[[20]]]).sort_index()        # exact duplicate row
            df = df.drop(index=30)                                  # missing trading day
        df.to_csv(raw / f"{sym.replace('^', '')}.csv", index=False)
    rf = root / "data" / "raw" / "risk_free"
    rf.mkdir(parents=True, exist_ok=True)
    rfd = pd.bdate_range("2022-12-15", "2024-03-29")
    rate = np.where(rfd < "2023-07-01", "4.50", "5.25").astype(object)
    rate[5] = "."                                             # FRED-style missing value
    pd.DataFrame({"observation_date": rfd.strftime("%Y-%m-%d"), "DTB3": rate}).to_csv(rf / "DTB3.csv", index=False)
    ext = root / "data" / "external"
    ext.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"Symbol": list(SYMBOLS), "Security": [f"{s} Corp" for s in SYMBOLS],
                  "GICS Sector": list(SYMBOLS.values()), "GICS Sub-Industry": "Fixture",
                  "Headquarters Location": "Nowhere", "Date added": "2000-01-01", "CIK": 1, "Founded": 1900}) \
        .to_csv(ext / "sp500_constituents.csv", index=False)
    (root / "settings.toml").write_text(SETTINGS)
    (root / "reports" / "tables").mkdir(parents=True, exist_ok=True)
    return root


if __name__ == "__main__":
    build(Path(sys.argv[1]))
