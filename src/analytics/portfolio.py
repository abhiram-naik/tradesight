"""Hypothetical portfolio engine with share-level accounting.

THIS IS A HYPOTHETICAL BACK-TEST, NOT REALISED PERFORMANCE.

Rules (config/settings.toml [portfolio]):
* Start with `initial_cash` USD on the first trading day.
* Equal-weight target across all stocks; trades execute at that day's Close.
* Whole shares only; what cannot be invested stays in cash (earning 0 %).
* `commission_per_trade` USD charged per symbol traded on a rebalance day.
* Strategies: 'quarterly' = rebalance on the first trading day of each quarter;
  'buy_and_hold' = buy once, never rebalance.
* Corporate actions: Yahoo's Close and Dividends are split-adjusted back in time,
  so share counts are in today's split-adjusted units and a split never changes
  them. Cash dividends are credited on the ex-date (shares held at the previous
  close x dividend per share) and sit in cash until the next rebalance.
Nothing here reads a price later than the trade date, so there is no look-ahead.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class PortfolioResult:
    name: str
    transactions: pd.DataFrame
    holdings: pd.DataFrame
    values: pd.DataFrame


def rebalance_dates(calendar: pd.Series, rule: str) -> set:
    d = pd.DatetimeIndex(calendar)
    if rule == "buy_and_hold":
        return {d[0]}
    if rule == "quarterly":
        q = d.to_period("Q")
        first = pd.Series(d).groupby(q).min()
        return set(first.tolist()) | {d[0]}
    if rule == "monthly":
        m = d.to_period("M")
        return set(pd.Series(d).groupby(m).min().tolist()) | {d[0]}
    raise ValueError(f"unknown rebalance rule {rule}")


def run_portfolio(prices: pd.DataFrame, symbols: list[str], initial_cash: float,
                  rule: str = "quarterly", commission: float = 0.0, name: str | None = None) -> PortfolioResult:
    """prices: long frame with symbol, trade_date, close, dividends."""
    p = prices[prices["symbol"].isin(symbols)]
    close = p.pivot(index="trade_date", columns="symbol", values="close").sort_index()[symbols]
    div = p.pivot(index="trade_date", columns="symbol", values="dividends").reindex_like(close).fillna(0.0)
    # A missing price (symbol did not trade / no bar) is valued at the last known
    # close and that symbol is NOT traded that day. A missing FIRST price is an error.
    stale = close.isna()
    if stale.iloc[0].any():
        raise ValueError(f"missing close prices on the first day for {list(close.columns[stale.iloc[0]])}")
    close = close.ffill()
    dates = close.index
    rb = rebalance_dates(pd.Series(dates), rule)
    n = len(symbols)
    shares = np.zeros(n)
    cash = float(initial_cash)
    tx, hold, vals = [], [], []
    prev_value = None
    for t in dates:
        c = close.loc[t].to_numpy()
        is_stale = stale.loc[t].to_numpy()
        dv = div.loc[t].to_numpy()
        dividends_cash = float(np.dot(shares, dv))  # shares held at previous close
        cash += dividends_cash
        fees = 0.0
        if t in rb:
            value = cash + float(np.dot(shares, c))
            investable = value - commission * n  # reserve worst-case fees
            target = np.floor((investable / n) / c)
            delta = np.where(is_stale, 0.0, target - shares)
            # sells first (frees cash), then buys
            for i in list(np.where(delta < 0)[0]) + list(np.where(delta > 0)[0]):
                q = int(delta[i])
                gross = q * c[i]
                cash -= gross + commission
                fees += commission
                shares[i] += q
                tx.append({"trade_date": t, "symbol": symbols[i], "side": "BUY" if q > 0 else "SELL",
                           "shares": abs(q), "price": c[i], "gross_amount": abs(gross), "commission": commission,
                           "cash_after": cash})
            if cash < -1e-6:
                raise AssertionError(f"negative cash on {t}: {cash}")
        mv = shares * c
        holdings_value = float(mv.sum())
        total = holdings_value + cash
        for i, s in enumerate(symbols):
            hold.append({"trade_date": t, "symbol": s, "shares": shares[i], "close": c[i], "market_value": mv[i],
                         "weight": mv[i] / total, "price_is_stale": bool(is_stale[i])})
        ret = (total / prev_value - 1.0) if prev_value else np.nan
        vals.append({"trade_date": t, "holdings_value": holdings_value, "cash": cash, "total_value": total,
                     "dividends_received": dividends_cash, "fees": fees, "is_rebalance": t in rb,
                     "stale_prices": int(is_stale.sum()),
                     "daily_return": ret})
        prev_value = total
    tx_df = pd.DataFrame(tx)
    if not tx_df.empty:
        tx_df.insert(0, "transaction_id", np.arange(1, len(tx_df) + 1))
    nm = name or rule
    for df in (tx_df, ):
        if not df.empty:
            df.insert(1, "portfolio", nm)
    hold_df = pd.DataFrame(hold)
    hold_df.insert(0, "portfolio", nm)
    val_df = pd.DataFrame(vals)
    val_df.insert(0, "portfolio", nm)
    val_df["cumulative_return"] = val_df["total_value"] / initial_cash - 1.0
    return PortfolioResult(nm, tx_df, hold_df, val_df)


def contributions(prices: pd.DataFrame, holdings: pd.DataFrame, values: pd.DataFrame) -> pd.DataFrame:
    """Exact daily return attribution.

    contribution_{i,t} = shares_{i,t-1} * (Close_{i,t} - Close_{i,t-1} + Div_{i,t}) / V_{t-1}
    Sum over i (minus fees_t / V_{t-1}) equals the portfolio daily return exactly.
    Also returns the dollar P&L so multi-period contributions add up exactly.
    """
    h = holdings.sort_values(["symbol", "trade_date"]).copy()
    px = prices[["symbol", "trade_date", "dividends"]]
    h = h.merge(px, on=["symbol", "trade_date"], how="left")
    h["prev_shares"] = h.groupby("symbol")["shares"].shift(1)
    h["prev_close"] = h.groupby("symbol")["close"].shift(1)
    h["pnl"] = h["prev_shares"] * (h["close"] - h["prev_close"] + h["dividends"].fillna(0.0))
    v = values[["trade_date", "total_value"]].copy()
    v["prev_value"] = v["total_value"].shift(1)
    h = h.merge(v[["trade_date", "prev_value"]], on="trade_date", how="left")
    h["contribution"] = h["pnl"] / h["prev_value"]
    return h.dropna(subset=["contribution"])[["portfolio", "trade_date", "symbol", "pnl", "contribution"]]


def adj_close_equal_weight(prices: pd.DataFrame, symbols: list[str], calendar: pd.Series,
                           rule: str = "quarterly") -> pd.Series:
    """Independent cross-check: frictionless equal-weight portfolio from Adj Close
    (fractional shares, dividends instantly reinvested). Weights are set to 1/N at
    the CLOSE of each rebalance day (incl. the first trading day) and drift with
    returns in between. A missing bar is valued at the last Adj Close, the same
    valuation rule the share-level engine uses."""
    cal = pd.DatetimeIndex(calendar)
    rb = rebalance_dates(pd.Series(cal), rule)
    px = prices[prices["symbol"].isin(symbols)].pivot(index="trade_date", columns="symbol", values="adj_close")
    px = px.reindex(cal)[symbols].ffill()
    r = (px / px.shift(1) - 1).iloc[1:]
    w = np.full(len(symbols), 1.0 / len(symbols))
    out = []
    for t in r.index:
        rt = r.loc[t].to_numpy()
        if np.isnan(rt).any():
            raise ValueError(f"missing returns on {t}")
        out.append(float(np.dot(w, rt)))
        grown = w * (1 + rt)
        w = grown / grown.sum()
        if t in rb:
            w = np.full(len(symbols), 1.0 / len(symbols))
    return pd.Series(out, index=r.index, name="ew_adjclose_return")
