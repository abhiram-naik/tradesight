"""Power BI (DAX) vs Python reconciliation.

    python -m src.analytics.reconcile_powerbi

powerbi/dax_values_read_from_dashboard.csv holds every number read off the five
dashboard screenshots in powerbi/screenshots/ (539 values: KPI cards, tables, matrices
and bar labels, in the filter context shown on each page). This script recomputes each
one in Python with the same definition the DAX measure uses and checks that the Python
value, rounded the way Power BI displays it, equals the displayed value.

A displayed value passes when |python - displayed| <= half of the last displayed digit
(for example 0.05 percentage points for "16.6%", 0.0005 for "0.874", $0.5 for "$461,583").

Writes reports/tables/reconciliation_powerbi_vs_python.csv and exits non-zero on any failure.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from src.analytics import metrics as m
from src.config import PROCESSED, ROOT, TABLES

BENCH = ("SPY", "^GSPC")


def parse_display(s: str) -> tuple[float, float]:
    """'-33.7%' -> (-0.337, 0.0005); '$461,583' -> (461583, 0.5); '0.874' -> (0.874, 0.0005)."""
    t = s.strip().replace("$", "").replace(",", "").replace("+", "")
    pct = t.endswith("%")
    t = t.rstrip("%")
    decimals = len(t.split(".")[1]) if "." in t else 0
    half = 0.5 * 10 ** (-decimals)
    v = float(t)
    return (v / 100, half / 100) if pct else (v, half)


def parse_ctx(ctx: str) -> dict:
    out = {}
    for part in ctx.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


class Data:
    def __init__(self):
        r = pd.read_csv(PROCESSED / "returns_daily.csv", parse_dates=["trade_date"])
        self.stock_ret = r[~r.symbol.isin(BENCH)].pivot(index="trade_date", columns="symbol", values="ret_total")
        t = pd.read_csv(PROCESSED / "daily_technicals.csv", parse_dates=["trade_date"])
        self.bench_ret = t[t.symbol.isin(BENCH)].pivot(index="trade_date", columns="symbol", values="ret_total")
        rf = pd.read_csv(PROCESSED / "risk_free_daily.csv", parse_dates=["trade_date"])
        self.rf = rf.set_index("trade_date")["rf_daily"]
        st = pd.read_csv(PROCESSED / "stocks.csv")
        self.sector_of = st[st.asset_type == "stock"].set_index("symbol")["sector"]
        self.values = pd.read_csv(PROCESSED / "portfolio_values_daily.csv", parse_dates=["trade_date"])
        self.holdings = pd.read_csv(PROCESSED / "portfolio_holdings_daily.csv", parse_dates=["trade_date"])
        self.contrib = pd.read_csv(PROCESSED / "portfolio_contributions_daily.csv", parse_dates=["trade_date"])
        self.stock_metrics = pd.read_csv(TABLES / "stock_metrics.csv").set_index("symbol")
        self.corr = pd.read_csv(TABLES / "correlation_matrix.csv").set_index("symbol")

    # ---- daily series exactly as the DAX "Daily Return" measures define them
    def basket(self, symbols) -> pd.Series:
        """[Stock Daily Return] = AVERAGE(Returns[ret_total]) over the stocks in filter context."""
        return self.stock_ret[list(symbols)].mean(axis=1, skipna=True).dropna()

    def portfolio(self, name) -> pd.Series:
        v = self.values[self.values.portfolio == name].set_index("trade_date")
        return v["daily_return"].dropna()


def window(s: pd.Series, ctx: dict) -> pd.Series:
    idx = s.index
    mask = np.ones(len(s), dtype=bool)
    if "year" in ctx:
        mask &= idx.year == int(ctx["year"])
    if "quarter" in ctx:
        mask &= idx.quarter == int(ctx["quarter"])
    return s[mask]


def kpi(metric: str, r: pd.Series, d: Data, bench: pd.Series | None) -> float:
    if metric == "total_return":
        return m.total_return(r)
    if metric == "annualized_return":
        return m.annualized_return(r)
    if metric == "annualized_volatility":
        return m.annualized_volatility(r)
    if metric == "sharpe_ratio":
        return m.sharpe_ratio(r, d.rf)
    if metric == "max_drawdown":
        return m.max_drawdown(r).max_drawdown
    if metric == "days":
        return float(len(r))
    if metric == "worst_day":
        return float(r.min())
    if metric == "var_95":
        return m.historical_var(r)
    if metric == "cvar_95":
        return m.historical_cvar(r)
    if metric == "beta":
        return m.beta(r, bench)
    if metric == "excess_vs_benchmark":
        return m.total_return(r) - m.total_return(bench)
    raise KeyError(metric)


def expected(row, d: Data) -> float:
    ctx = parse_ctx(row.filter_context)
    bench_sym = ctx.get("benchmark", "SPY")
    bench = window(d.bench_ret[bench_sym].dropna(), ctx)
    ent, metric, visual = row.entity, row.metric, row.visual

    if visual == "Correlation matrix":
        a, b = ent.split("|")
        return float(d.corr.loc[a, b])
    if metric == "max_drawdown_static":
        return float(d.stock_metrics.loc[ent, "max_drawdown"])
    if metric in ("end_value", "dividends", "weight_at_end", "profit_contribution"):
        port = ctx.get("portfolio", "quarterly")
        v = d.values[d.values.portfolio == port]
        if metric == "end_value":
            return float(v.total_value.iloc[-1])
        if metric == "dividends":
            return float(v.dividends_received.sum())
        if metric == "profit_contribution":
            c = d.contrib[d.contrib.portfolio == port]
            return float(c[c.symbol == ent].pnl.sum())
        last = v.trade_date.max()
        h = d.holdings[(d.holdings.portfolio == port) & (d.holdings.trade_date == last)]
        h = h.assign(sector=h.symbol.map(d.sector_of))
        return float(h[h.sector == ent].market_value.sum() / v[v.trade_date == last].total_value.iloc[0])

    if ent in BENCH:
        r = window(d.bench_ret[ent].dropna(), ctx)
    elif ent in ("quarterly", "buy_and_hold"):
        r = window(d.portfolio(ent), ctx)
    elif ent.startswith("EW basket"):
        r = window(d.basket(d.sector_of.index), ctx)
    elif ent in d.sector_of.values:
        r = window(d.basket(d.sector_of[d.sector_of == ent].index), ctx)
    else:
        r = window(d.basket([ent]), ctx)
    return kpi(metric, r, d, bench)


def run() -> pd.DataFrame:
    shown = pd.read_csv(ROOT / "powerbi" / "dax_values_read_from_dashboard.csv")
    d = Data()
    out = []
    for row in shown.itertuples(index=False):
        disp, half = parse_display(row.displayed_in_power_bi)
        py = expected(row, d)
        diff = abs(py - disp)
        out.append({**row._asdict(), "displayed_value": disp, "python_value": py, "abs_diff": diff,
                    "tolerance_half_last_digit": half, "passed": bool(diff <= half + 1e-12)})
    res = pd.DataFrame(out)
    res.to_csv(TABLES / "reconciliation_powerbi_vs_python.csv", index=False, float_format="%.10g")
    return res


if __name__ == "__main__":
    res = run()
    print(f"{int(res.passed.sum())}/{len(res)} Power BI values match Python")
    bad = res[~res.passed]
    if len(bad):
        print(bad[["page", "visual", "filter_context", "entity", "metric", "displayed_in_power_bi", "python_value"]].to_string())
        sys.exit(1)
