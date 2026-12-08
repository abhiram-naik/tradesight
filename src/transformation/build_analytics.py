"""Processed data -> analytical tables (Python side of every KPI).

    python -m src.transformation.build_analytics

Writes daily-level tables to data/processed/ (contain Yahoo-derived prices, NOT
committed) and aggregated KPI tables to reports/tables/ (committed).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.analytics import metrics as m
from src.analytics.portfolio import adj_close_equal_weight, contributions, run_portfolio
from src.config import PROCESSED, TABLES, load_settings


def load_processed():
    rd = lambda n: pd.read_csv(PROCESSED / n, parse_dates=["trade_date"])  # noqa: E731
    return (rd("prices_daily.csv"), rd("returns_daily.csv"), rd("calendar.csv"), rd("risk_free_daily.csv"),
            pd.read_csv(PROCESSED / "stocks.csv"))


def series_metrics(r: pd.Series, rf: pd.Series, bench: pd.Series | None, td: int, conf: float) -> dict:
    dd = m.max_drawdown(r)
    return {
        "trading_days": int(r.count()),
        "first_return_date": r.index.min().date(), "last_return_date": r.index.max().date(),
        "total_return": m.total_return(r),
        "annualized_return": m.annualized_return(r, td),
        "avg_daily_return": float(r.mean()),
        "daily_volatility": float(r.std(ddof=1)),
        "annualized_volatility": m.annualized_volatility(r, td),
        "sharpe_ratio": m.sharpe_ratio(r, rf.reindex(r.index), td),
        "max_drawdown": dd.max_drawdown,
        "mdd_peak_date": None if dd.peak_date is None else pd.Timestamp(dd.peak_date).date(),
        "mdd_trough_date": None if dd.trough_date is None else pd.Timestamp(dd.trough_date).date(),
        "mdd_recovery_date": None if dd.recovery_date is None else pd.Timestamp(dd.recovery_date).date(),
        "beta_vs_spy": m.beta(r, bench) if bench is not None else np.nan,
        "var_95_1d": m.historical_var(r, conf),
        "cvar_95_1d": m.historical_cvar(r, conf),
        "best_day_return": float(r.max()), "best_day": r.idxmax().date(),
        "worst_day_return": float(r.min()), "worst_day": r.idxmin().date(),
        "pct_positive_days": float((r > 0).mean()),
    }


def main() -> int:
    s = load_settings()
    td, conf, bm = s.trading_days, s.var_confidence, s.primary_benchmark
    prices, rets, cal, rf, stocks = load_processed()
    TABLES.mkdir(parents=True, exist_ok=True)
    rf_s = rf.set_index("trade_date")["rf_daily"]
    R = rets.pivot(index="trade_date", columns="symbol", values="ret_total")
    bench = R[bm]
    sector_of = stocks.set_index("symbol")["sector"]

    # ---- per-symbol full-period metrics -------------------------------------
    rows = []
    for sym in s.all_symbols:
        r = R[sym].dropna()
        d = {"symbol": sym, **series_metrics(r, rf_s, bench, td, conf)}
        pv = prices[prices.symbol == sym]
        d["avg_daily_volume"] = float(pv["volume"].mean())
        d["avg_daily_dollar_volume"] = float((pv["volume"] * pv["close"]).mean())
        d["total_volume"] = float(pv["volume"].sum())
        rows.append(d)
    sm = pd.DataFrame(rows).merge(stocks[["symbol", "company_name", "sector", "asset_type"]], on="symbol")
    sm["return_rank"] = sm.loc[sm.asset_type == "stock", "total_return"].rank(ascending=False, method="min")
    sm["sharpe_rank"] = sm.loc[sm.asset_type == "stock", "sharpe_ratio"].rank(ascending=False, method="min")
    sm.to_csv(TABLES / "stock_metrics.csv", index=False, float_format="%.10g")

    # ---- yearly metrics per symbol ---------------------------------------------
    yr = []
    for sym in s.all_symbols:
        r = R[sym].dropna()
        for y, ry in r.groupby(r.index.year):
            yr.append({"symbol": sym, "year": y, "return": m.total_return(ry),
                       "annualized_volatility": m.annualized_volatility(ry, td),
                       "max_drawdown": m.max_drawdown(ry).max_drawdown})
    pd.DataFrame(yr).to_csv(TABLES / "yearly_metrics.csv", index=False, float_format="%.10g")

    # ---- weekly / monthly / quarterly returns ---------------------------------
    for freq, fname, label in (("W-FRI", "weekly_returns.csv", "week_ending"), ("ME", "monthly_returns.csv", "year_month"),
                               ("QE", "quarterly_returns.csv", "year_quarter")):
        parts = []
        for sym in s.all_symbols:
            pr = m.period_returns(R[sym].dropna(), freq)
            parts.append(pd.DataFrame({"symbol": sym, label: pr.index.astype(str), "return": pr.to_numpy()}))
        out = pd.concat(parts, ignore_index=True)
        if label == "week_ending":
            out[label] = out[label].str.split("/").str[1]
        out.to_csv(TABLES / fname if freq != "W-FRI" else PROCESSED / fname, index=False, float_format="%.10g")
    mr = pd.read_csv(TABLES / "monthly_returns.csv")
    mr["prev_month_return"] = mr.groupby("symbol")["return"].shift(1)
    mr["mom_change_pp"] = mr["return"] - mr["prev_month_return"]
    mr.to_csv(TABLES / "monthly_returns.csv", index=False, float_format="%.10g")

    # ---- sector (equal-weighted members, daily) ---------------------------------
    st = rets.merge(stocks[["symbol", "sector"]], on="symbol")
    st = st[st.sector != "Benchmark"]
    sec_daily = st.groupby(["sector", "trade_date"])["ret_total"].agg(["mean", "count"]).reset_index() \
        .rename(columns={"mean": "ret_total", "count": "n_stocks"})
    sec_daily.to_csv(PROCESSED / "sector_returns_daily.csv", index=False, date_format="%Y-%m-%d", float_format="%.12g")
    srows = []
    for sec, g in sec_daily.groupby("sector"):
        r = g.set_index("trade_date")["ret_total"]
        d = {"sector": sec, **series_metrics(r, rf_s, bench, td, conf)}
        vol = prices.merge(stocks[["symbol", "sector"]], on="symbol")
        vol = vol[vol.sector == sec]
        d["avg_daily_dollar_volume"] = float((vol["volume"] * vol["close"]).groupby(vol["trade_date"]).sum().mean())
        d["n_stocks"] = int(g["n_stocks"].max())
        srows.append(d)
    secm = pd.DataFrame(srows).sort_values("total_return", ascending=False)
    secm["return_rank"] = secm["total_return"].rank(ascending=False, method="min").astype(int)
    secm.to_csv(TABLES / "sector_metrics.csv", index=False, float_format="%.10g")
    sq = []
    for sec, g in sec_daily.groupby("sector"):
        pr = m.period_returns(g.set_index("trade_date")["ret_total"], "QE")
        sq.append(pd.DataFrame({"sector": sec, "year_quarter": pr.index.astype(str), "return": pr.to_numpy()}))
    sq = pd.concat(sq)
    sq["rank_in_quarter"] = sq.groupby("year_quarter")["return"].rank(ascending=False, method="min").astype(int)
    sq.to_csv(TABLES / "sector_quarterly_returns.csv", index=False, float_format="%.10g")

    # ---- daily technicals: moving averages, rolling stats, volume anomalies ------
    tech = []
    for sym, g in prices.groupby("symbol"):
        g = g.set_index("trade_date").sort_index()
        r = R[sym].reindex(g.index)
        t = pd.DataFrame({"symbol": sym, "trade_date": g.index, "adj_close": g["adj_close"].to_numpy(),
                          "close": g["close"].to_numpy(), "volume": g["volume"].to_numpy(),
                          "ret_total": r.to_numpy(),
                          "sma_20": m.sma(g["adj_close"], 20).to_numpy(), "sma_50": m.sma(g["adj_close"], 50).to_numpy(),
                          "sma_200": m.sma(g["adj_close"], 200).to_numpy(),
                          "rolling_252d_return": m.rolling_return(g["adj_close"], 252).to_numpy(),
                          "rolling_63d_vol_ann": (r.rolling(63, min_periods=63).std(ddof=1) * np.sqrt(td)).to_numpy(),
                          "volume_z_60d": m.volume_zscore(g["volume"], 60).to_numpy()})
        t["drawdown"] = m.drawdown_series(g["adj_close"]).to_numpy()
        tech.append(t)
    tech = pd.concat(tech, ignore_index=True)
    tech.to_csv(PROCESSED / "daily_technicals.csv", index=False, date_format="%Y-%m-%d", float_format="%.10g")
    anomalies = tech[(tech.volume_z_60d >= 4) & tech.symbol.isin(s.stocks)]
    anomalies = anomalies[["symbol", "trade_date", "volume", "volume_z_60d", "ret_total"]].sort_values("volume_z_60d", ascending=False)
    anomalies.to_csv(TABLES / "volume_anomalies.csv", index=False, date_format="%Y-%m-%d", float_format="%.6g")

    # ---- correlation ---------------------------------------------------------------
    corr = R[s.stocks + [bm]].corr()
    corr.to_csv(TABLES / "correlation_matrix.csv", float_format="%.6f")
    corr.stack().rename_axis(["symbol_a", "symbol_b"]).rename("correlation").reset_index() \
        .to_csv(TABLES / "correlation_long.csv", index=False, float_format="%.6f")

    # ---- portfolios --------------------------------------------------------------
    pc = s.portfolio
    res = {k: run_portfolio(prices, s.stocks, pc["initial_cash"], k, pc["commission_per_trade"], name=k)
           for k in ("quarterly", "buy_and_hold")}
    PROCESSED.mkdir(exist_ok=True)
    pd.concat([r.values for r in res.values()]).to_csv(PROCESSED / "portfolio_values_daily.csv", index=False,
                                                       date_format="%Y-%m-%d", float_format="%.10g")
    pd.concat([r.holdings for r in res.values()]).to_csv(PROCESSED / "portfolio_holdings_daily.csv", index=False,
                                                         date_format="%Y-%m-%d", float_format="%.10g")
    pd.concat([r.transactions for r in res.values()]).to_csv(TABLES / "portfolio_transactions.csv", index=False,
                                                             date_format="%Y-%m-%d", float_format="%.10g")
    pm, contrib_rows = [], []
    for k, r in res.items():
        v = r.values.set_index("trade_date")
        pr = v["daily_return"].dropna()
        d = {"portfolio": k, **series_metrics(pr, rf_s, bench, td, conf)}
        d["start_value"] = float(v["total_value"].iloc[0])
        d["end_value"] = float(v["total_value"].iloc[-1])
        d["dividends_received"] = float(v["dividends_received"].sum())
        d["fees_paid"] = float(v["fees"].sum())
        d["avg_cash_weight"] = float((v["cash"] / v["total_value"]).mean())
        d["n_transactions"] = int(len(r.transactions))
        d["var_95_1d_usd_on_end_value"] = d["var_95_1d"] * d["end_value"]
        bench_r = bench.reindex(pr.index)
        d["benchmark_total_return"] = m.total_return(bench_r)
        d["excess_total_return_vs_spy"] = d["total_return"] - d["benchmark_total_return"]
        cross = adj_close_equal_weight(prices, s.stocks, cal["trade_date"], k)
        d["crosscheck_adjclose_total_return"] = m.total_return(cross)
        d["crosscheck_difference"] = d["total_return"] - d["crosscheck_adjclose_total_return"]
        pm.append(d)
        c = contributions(prices, r.holdings, r.values)
        c["sector"] = c["symbol"].map(sector_of)
        contrib_rows.append(c)
    pm = pd.DataFrame(pm)
    for b in s.benchmark_symbols:
        rb = R[b].dropna()
        pm = pd.concat([pm, pd.DataFrame([{"portfolio": f"benchmark {b}", **series_metrics(rb, rf_s, bench, td, conf)}])])
    pm.to_csv(TABLES / "portfolio_metrics.csv", index=False, float_format="%.10g")
    contrib = pd.concat(contrib_rows)
    contrib.to_csv(PROCESSED / "portfolio_contributions_daily.csv", index=False, date_format="%Y-%m-%d", float_format="%.12g")
    by_sym = contrib.groupby(["portfolio", "sector", "symbol"])["pnl"].sum().reset_index()
    by_sym["pnl_share_of_total"] = by_sym["pnl"] / by_sym.groupby("portfolio")["pnl"].transform("sum")
    by_sym.to_csv(TABLES / "portfolio_contribution_by_stock.csv", index=False, float_format="%.10g")
    by_sec = contrib.groupby(["portfolio", "sector"])["pnl"].sum().reset_index()
    by_sec["pnl_share_of_total"] = by_sec["pnl"] / by_sec.groupby("portfolio")["pnl"].transform("sum")
    by_sec.sort_values(["portfolio", "pnl"], ascending=[True, False]).to_csv(
        TABLES / "portfolio_contribution_by_sector.csv", index=False, float_format="%.10g")
    # monthly portfolio vs benchmark (derived, committed)
    pv = pd.concat([r.values for r in res.values()])
    mon = []
    for k, g in pv.groupby("portfolio"):
        pr = m.period_returns(g.set_index("trade_date")["daily_return"].dropna(), "ME")
        mon.append(pd.DataFrame({"series": k, "year_month": pr.index.astype(str), "return": pr.to_numpy()}))
    for b in s.benchmark_symbols:
        pr = m.period_returns(R[b].dropna(), "ME")
        mon.append(pd.DataFrame({"series": b, "year_month": pr.index.astype(str), "return": pr.to_numpy()}))
    mon = pd.concat(mon)
    mon["growth_of_1"] = mon.groupby("series")["return"].transform(lambda x: (1 + x).cumprod())
    mon.to_csv(TABLES / "portfolio_vs_benchmark_monthly.csv", index=False, float_format="%.10g")
    # end-of-period allocation
    for k, r in res.items():
        last = r.holdings[r.holdings.trade_date == r.holdings.trade_date.max()].copy()
        last["sector"] = last["symbol"].map(sector_of)
        last.to_csv(TABLES / f"portfolio_final_allocation_{k}.csv", index=False, date_format="%Y-%m-%d", float_format="%.10g")

    # ---- market regimes (benchmark by year) -------------------------------------
    (pd.read_csv(TABLES / "yearly_metrics.csv").query("symbol == @bm")
       .to_csv(TABLES / "market_yearly_spy.csv", index=False, float_format="%.10g"))
    summary = {"stocks": len(s.stocks), "sessions": int(len(cal)),
               "first_session": str(cal.trade_date.min().date()), "last_session": str(cal.trade_date.max().date())}
    (TABLES / "run_summary.json").write_text(json.dumps(summary, indent=2))
    print("analytics tables written:", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
