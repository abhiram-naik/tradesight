"""Consistency checks of the analytics outputs on the fixture (KPI-level)."""
import numpy as np
import pandas as pd
import pytest

from src.analytics import metrics as m


def test_stock_metrics_recomputed_from_returns(fixture_run):
    root, _ = fixture_run
    sm = pd.read_csv(root / "reports/tables/stock_metrics.csv").set_index("symbol")
    r = pd.read_csv(root / "data/processed/returns_daily.csv", parse_dates=["trade_date"])
    aaa = r[r.symbol == "AAA"].set_index("trade_date").ret_total
    assert sm.loc["AAA", "total_return"] == pytest.approx(m.total_return(aaa), rel=1e-9)
    assert sm.loc["AAA", "annualized_volatility"] == pytest.approx(aaa.std(ddof=1) * np.sqrt(252), rel=1e-9)
    assert sm.loc["SPY", "beta_vs_spy"] == pytest.approx(1.0, abs=1e-12)


def test_monthly_returns_compound_to_total(fixture_run):
    root, _ = fixture_run
    mr = pd.read_csv(root / "reports/tables/monthly_returns.csv")
    sm = pd.read_csv(root / "reports/tables/stock_metrics.csv").set_index("symbol")
    for sym, g in mr.groupby("symbol"):
        assert np.prod(1 + g["return"]) - 1 == pytest.approx(sm.loc[sym, "total_return"], rel=1e-8)


def test_portfolio_value_identity(fixture_run):
    root, _ = fixture_run
    v = pd.read_csv(root / "data/processed/portfolio_values_daily.csv")
    assert np.allclose(v.holdings_value + v.cash, v.total_value)
    assert (v.cash >= -1e-6).all()
    h = pd.read_csv(root / "data/processed/portfolio_holdings_daily.csv")
    w = h.groupby(["portfolio", "trade_date"]).weight.sum().reset_index()
    vv = v.set_index(["portfolio", "trade_date"])
    cash_w = (vv.cash / vv.total_value).reindex(pd.MultiIndex.from_frame(w[["portfolio", "trade_date"]]))
    assert np.allclose(w.weight.to_numpy() + cash_w.to_numpy(), 1.0)  # stock weights + cash weight = 100 %


def test_portfolio_contribution_adds_up(fixture_run):
    root, _ = fixture_run
    c = pd.read_csv(root / "reports/tables/portfolio_contribution_by_stock.csv")
    pm = pd.read_csv(root / "reports/tables/portfolio_metrics.csv").set_index("portfolio")
    for p, g in c.groupby("portfolio"):
        pnl_total = pm.loc[p, "end_value"] - pm.loc[p, "start_value"] + pm.loc[p, "fees_paid"]
        # P&L by stock + fees paid after day one == change in value
        fees_first_day = pd.read_csv(root / "data/processed/portfolio_values_daily.csv").query("portfolio == @p").fees.iloc[0]
        assert g.pnl.sum() == pytest.approx(pnl_total - fees_first_day, rel=1e-9)


def test_sector_daily_return_is_member_average(fixture_run):
    root, _ = fixture_run
    s = pd.read_csv(root / "data/processed/sector_returns_daily.csv")
    r = pd.read_csv(root / "data/processed/returns_daily.csv")
    d = s.trade_date.iloc[5]
    ut = r[(r.trade_date == d) & r.symbol.isin(["CCC", "DDD"])].ret_total.mean()
    assert s[(s.sector == "Utilities") & (s.trade_date == d)].ret_total.iloc[0] == pytest.approx(ut)
