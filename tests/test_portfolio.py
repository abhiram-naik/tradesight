"""Portfolio engine tests on a tiny hand-checked price set."""
import numpy as np
import pandas as pd
import pytest

from src.analytics.portfolio import adj_close_equal_weight, contributions, rebalance_dates, run_portfolio

DATES = pd.to_datetime(["2024-03-27", "2024-03-28", "2024-04-01", "2024-04-02"])


def make_prices(div_b_on=None, div=0.0):
    rows = []
    a = [10.0, 11.0, 12.0, 12.0]
    b = [20.0, 20.0, 18.0, 19.0]
    for i, d in enumerate(DATES):
        rows.append({"symbol": "A", "trade_date": d, "close": a[i], "dividends": 0.0})
        rows.append({"symbol": "B", "trade_date": d, "close": b[i],
                     "dividends": div if (div_b_on is not None and d == DATES[div_b_on]) else 0.0})
    return pd.DataFrame(rows)


def test_rebalance_dates_first_day_of_quarter():
    rb = rebalance_dates(pd.Series(DATES), "quarterly")
    assert rb == {DATES[0], DATES[2]}
    assert rebalance_dates(pd.Series(DATES), "buy_and_hold") == {DATES[0]}


def test_initial_purchase_whole_shares_and_cash():
    res = run_portfolio(make_prices(), ["A", "B"], 1000.0, "buy_and_hold")
    first = res.holdings[res.holdings.trade_date == DATES[0]].set_index("symbol")
    assert first.loc["A", "shares"] == 50 and first.loc["B", "shares"] == 25
    v = res.values.set_index("trade_date")
    assert v.loc[DATES[0], "cash"] == pytest.approx(0.0)
    # day 2: 50*11 + 25*20 = 1050
    assert v.loc[DATES[1], "total_value"] == pytest.approx(1050.0)
    assert v.loc[DATES[1], "daily_return"] == pytest.approx(0.05)


def test_quarterly_rebalance_trades_back_to_equal_weight():
    res = run_portfolio(make_prices(), ["A", "B"], 1000.0, "quarterly")
    v = res.values.set_index("trade_date")
    # 2024-04-01 before trading: 50*12 + 25*18 = 1050 -> 525 each -> A 43 sh (516), B 29 sh (522), cash 12
    h = res.holdings[res.holdings.trade_date == DATES[2]].set_index("symbol")
    assert h.loc["A", "shares"] == 43 and h.loc["B", "shares"] == 29
    assert v.loc[DATES[2], "cash"] == pytest.approx(1050 - 516 - 522)
    assert v.loc[DATES[2], "total_value"] == pytest.approx(1050.0)  # trading at close doesn't change value
    tx = res.transactions[res.transactions.trade_date == DATES[2]]
    assert list(tx.side) == ["SELL", "BUY"]  # sells execute first


def test_dividend_credited_on_ex_date_to_cash():
    res = run_portfolio(make_prices(div_b_on=1, div=0.5), ["A", "B"], 1000.0, "buy_and_hold")
    v = res.values.set_index("trade_date")
    assert v.loc[DATES[1], "dividends_received"] == pytest.approx(25 * 0.5)
    assert v.loc[DATES[1], "cash"] == pytest.approx(12.5)


def test_commission_reduces_value_and_cash_never_negative():
    res = run_portfolio(make_prices(), ["A", "B"], 1000.0, "quarterly", commission=5.0)
    assert (res.values["cash"] >= -1e-9).all()
    assert res.values["fees"].sum() == pytest.approx(5.0 * len(res.transactions))


def test_contributions_sum_to_portfolio_return():
    prices = make_prices(div_b_on=3, div=0.3)
    res = run_portfolio(prices, ["A", "B"], 1000.0, "quarterly")
    c = contributions(prices, res.holdings, res.values)
    by_day = c.groupby("trade_date")["contribution"].sum()
    port = res.values.set_index("trade_date")["daily_return"].dropna()
    pd.testing.assert_series_equal(by_day, port, check_names=False, check_exact=False, rtol=1e-12)
    total_pnl = res.values["total_value"].iloc[-1] - 1000.0
    assert c["pnl"].sum() == pytest.approx(total_pnl)


def test_adj_close_cross_check_matches_hand_calc():
    px = pd.DataFrame({"symbol": ["A"] * 4 + ["B"] * 4, "trade_date": list(DATES) * 2,
                       "adj_close": [10.0, 11.0, 11.0, 12.1, 20.0, 20.0, 20.0, 20.0]})
    out = adj_close_equal_weight(px, ["A", "B"], pd.Series(DATES), "buy_and_hold")
    assert out.iloc[0] == pytest.approx(0.05)
    # buy and hold: weights drift to A = 0.55/1.05 before A's +10 % on day 4
    assert out.iloc[2] == pytest.approx(0.55 / 1.05 * 0.1)


def test_missing_first_price_raises():
    p = make_prices()
    p.loc[0, "close"] = np.nan
    with pytest.raises(ValueError):
        run_portfolio(p, ["A", "B"], 1000.0)


def test_missing_price_valued_at_last_close_and_not_traded():
    p = make_prices()
    p = p[~((p.symbol == "B") & (p.trade_date == DATES[2]))]  # B has no bar on the rebalance day
    res = run_portfolio(p, ["A", "B"], 1000.0, "quarterly")
    v = res.values.set_index("trade_date")
    assert v.loc[DATES[2], "stale_prices"] == 1
    assert v.loc[DATES[2], "total_value"] == pytest.approx(50 * 12 + 25 * 20)  # B valued at 20 (last close)
    assert set(res.transactions[res.transactions.trade_date == DATES[2]].symbol) <= {"A"}
