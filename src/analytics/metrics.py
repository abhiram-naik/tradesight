"""Pure financial metric functions (no I/O).

Conventions (see reports/kpi_dictionary.md):
* Returns are SIMPLE returns r_t = P_t / P_{t-1} - 1 on Adj Close (total return).
* Multi-period returns COMPOUND daily returns: R = prod(1 + r_t) - 1.
* Annualisation uses 252 trading days. Volatility uses the sample std (ddof=1).
* Missing prices are never filled before computing returns; a return needs two
  consecutive available observations of the same series.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def simple_returns(prices: pd.Series) -> pd.Series:
    """Daily simple returns; the first observation has no return and is dropped."""
    p = prices.astype(float)
    if (p <= 0).any():
        raise ValueError("prices must be strictly positive")
    return (p / p.shift(1) - 1.0).iloc[1:]


def total_return(returns: pd.Series) -> float:
    r = returns.dropna()
    if r.empty:
        return float("nan")
    return float(np.prod(1.0 + r.to_numpy()) - 1.0)


def annualized_return(returns: pd.Series, periods_per_year: int = TRADING_DAYS) -> float:
    """Geometric (CAGR-style) annualised return over the number of return periods."""
    r = returns.dropna()
    n = len(r)
    if n == 0:
        return float("nan")
    growth = 1.0 + total_return(r)
    if growth <= 0:
        return -1.0
    return float(growth ** (periods_per_year / n) - 1.0)


def annualized_volatility(returns: pd.Series, periods_per_year: int = TRADING_DAYS) -> float:
    r = returns.dropna()
    if len(r) < 2:
        return float("nan")
    return float(r.std(ddof=1) * math.sqrt(periods_per_year))


def sharpe_ratio(returns: pd.Series, rf_daily: pd.Series | float = 0.0,
                 periods_per_year: int = TRADING_DAYS) -> float:
    """Annualised Sharpe = mean(excess) / std(excess) * sqrt(252).

    rf_daily must be on the same dates as `returns` (a daily rate, not % p.a.).
    Returns NaN when excess-return volatility is zero (divide-by-zero guard).
    """
    r = returns.dropna()
    if isinstance(rf_daily, pd.Series):
        rf = rf_daily.reindex(r.index)
        if rf.isna().any():
            raise ValueError("risk-free rate missing on some return dates")
        ex = r - rf
    else:
        ex = r - float(rf_daily)
    if len(ex) < 2:
        return float("nan")
    sd = ex.std(ddof=1)
    if not np.isfinite(sd) or sd == 0:
        return float("nan")
    return float(ex.mean() / sd * math.sqrt(periods_per_year))


@dataclass(frozen=True)
class Drawdown:
    max_drawdown: float          # negative number, e.g. -0.34 = -34 %
    peak_date: object
    trough_date: object
    recovery_date: object | None  # first date wealth regained the peak, None if never


def wealth_index(returns: pd.Series, start_value: float = 1.0) -> pd.Series:
    return start_value * (1.0 + returns.dropna()).cumprod()


def drawdown_series(values: pd.Series) -> pd.Series:
    v = values.astype(float)
    return v / v.cummax() - 1.0


def max_drawdown_from_values(values: pd.Series) -> Drawdown:
    """Max drawdown of a value series (portfolio value or price level)."""
    v = values.dropna().astype(float)
    if v.empty:
        return Drawdown(float("nan"), None, None, None)
    dd = drawdown_series(v)
    trough = dd.idxmin()
    mdd = float(dd.loc[trough])
    if mdd == 0:
        return Drawdown(0.0, None, None, None)
    peak = v.loc[:trough].idxmax()
    after = v.loc[trough:]
    rec = after[after >= v.loc[peak]]
    return Drawdown(mdd, peak, trough, rec.index[0] if len(rec) else None)


def max_drawdown(returns: pd.Series) -> Drawdown:
    """Max drawdown from returns. The wealth index starts at 1.0 BEFORE the first
    return, so a loss on day one counts as a drawdown."""
    r = returns.dropna()
    if r.empty:
        return Drawdown(float("nan"), None, None, None)
    w = wealth_index(r)
    start = pd.Series([1.0], index=[pd.NaT])
    full = pd.concat([start, w])
    dd = full / full.cummax() - 1.0
    trough = dd.iloc[1:].idxmin()
    mdd = float(dd.loc[trough])
    if mdd == 0:
        return Drawdown(0.0, None, None, None)
    peak = full.loc[:trough].idxmax()
    peak_level = full.loc[peak]
    after = w.loc[trough:]
    rec = after[after >= peak_level]
    return Drawdown(mdd, None if pd.isna(peak) else peak, trough, rec.index[0] if len(rec) else None)


def beta(asset: pd.Series, benchmark: pd.Series) -> float:
    """cov(asset, bench) / var(bench) on dates where BOTH have a return (ddof=1)."""
    df = pd.concat([asset, benchmark], axis=1, join="inner").dropna()
    if len(df) < 2:
        return float("nan")
    var_b = df.iloc[:, 1].var(ddof=1)
    if var_b == 0 or not np.isfinite(var_b):
        return float("nan")
    return float(df.iloc[:, 0].cov(df.iloc[:, 1]) / var_b)


def historical_var(returns: pd.Series, confidence: float = 0.95) -> float:
    """1-day historical VaR as a POSITIVE loss fraction: -quantile(r, 1-confidence).

    Uses linear interpolation between order statistics, identical to numpy's
    default and PostgreSQL's PERCENTILE_CONT, so Python and SQL agree exactly.
    """
    r = returns.dropna()
    if r.empty:
        return float("nan")
    return float(-np.quantile(r.to_numpy(), 1.0 - confidence, method="linear"))


def historical_cvar(returns: pd.Series, confidence: float = 0.95) -> float:
    """Expected shortfall: average loss on days at or beyond the VaR threshold."""
    r = returns.dropna()
    if r.empty:
        return float("nan")
    q = np.quantile(r.to_numpy(), 1.0 - confidence, method="linear")
    tail = r[r <= q]
    return float(-tail.mean())


def period_returns(returns: pd.Series, freq: str) -> pd.Series:
    """Compound daily returns into calendar periods. freq: 'W-FRI', 'ME', 'QE', 'YE'."""
    r = returns.dropna()
    idx = pd.DatetimeIndex(r.index)
    s = pd.Series(r.to_numpy(), index=idx)
    out = (1.0 + s).groupby(s.index.to_period(freq.replace("ME", "M").replace("QE", "Q").replace("YE", "Y"))).prod() - 1.0
    return out


def sma(prices: pd.Series, window: int) -> pd.Series:
    """Simple moving average; NaN until a full window of observations exists."""
    return prices.rolling(window, min_periods=window).mean()


def rolling_return(prices: pd.Series, window: int) -> pd.Series:
    """Trailing `window`-day return P_t / P_{t-window} - 1 (uses only past data)."""
    return prices / prices.shift(window) - 1.0


def volume_zscore(volume: pd.Series, window: int = 60) -> pd.Series:
    """Volume z-score versus the PREVIOUS `window` days (excludes today -> no look-ahead)."""
    v = volume.astype(float)
    prev = v.shift(1)
    mu = prev.rolling(window, min_periods=window).mean()
    sd = prev.rolling(window, min_periods=window).std(ddof=1)
    z = (v - mu) / sd
    return z.where(sd > 0)


def rf_annual_to_daily(rate_pct: pd.Series, periods_per_year: int = TRADING_DAYS) -> pd.Series:
    """FRED DTB3 (% per year) -> daily rate by geometric de-annualisation (1+r)^(1/252)-1."""
    return (1.0 + rate_pct.astype(float) / 100.0) ** (1.0 / periods_per_year) - 1.0
