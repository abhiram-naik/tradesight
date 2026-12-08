"""Cleaning pipeline tests on the synthetic fixture (known, planted data problems)."""
import pandas as pd
import pytest

from src.cleaning import quality as q


def read(root, rel, **kw):
    return pd.read_csv(root / rel, **kw)


def test_dates_parsed_as_exchange_local_dates():
    s = pd.Series(["2016-01-04 00:00:00-05:00", "2020-07-01 00:00:00-04:00", "garbage"])
    out = q.parse_dates(s)
    assert out.iloc[0] == pd.Timestamp("2016-01-04") and out.iloc[1] == pd.Timestamp("2020-07-01")
    assert pd.isna(out.iloc[2])


def test_non_numeric_values_reported():
    df = pd.DataFrame({"symbol": ["X", "X"], "raw_date": ["d1", "d2"], "open": ["1", "abc"], "high": ["1", "1"],
                       "low": ["1", "1"], "close": ["1", "1"], "adj_close": ["1", "1"], "volume": ["1", "1"],
                       "dividends": ["0", "0"], "stock_splits": ["0", "0"], "capital_gains": ["0", "0"]})
    out, rep = q.coerce_numeric(df)
    assert len(rep) == 1 and rep.iloc[0]["column"] == "open" and pd.isna(out.loc[1, "open"])


def test_duplicate_removed_and_counts(fixture_run):
    root, _ = fixture_run
    staged = read(root, "data/staging/prices_staged.csv")
    assert not staged.duplicated(["symbol", "trade_date"]).any()
    raw_ddd = read(root, "data/raw/prices/DDD.csv")
    assert len(raw_ddd) - 1 == (staged.symbol == "DDD").sum()  # exactly one duplicate dropped


def test_ohlc_violation_flagged_not_deleted(fixture_run):
    root, _ = fixture_run
    staged = read(root, "data/staging/prices_staged.csv", keep_default_na=False)
    flagged = staged[(staged.symbol == "DDD") & staged.quality_flags.str.contains("high_below_low")]
    assert len(flagged) == 1


def test_missing_trading_day_detected_and_no_return_across_gap(fixture_run):
    root, _ = fixture_run
    gaps = read(root, "reports/tables/dq_calendar_gaps.csv")
    assert (gaps.symbol == "DDD").sum() == 1
    gap_day = gaps.loc[gaps.symbol == "DDD", "trade_date"].iloc[0]
    cal = read(root, "data/processed/calendar.csv")
    next_day = cal.trade_date[cal.trade_date > gap_day].iloc[0]
    rets = read(root, "data/processed/returns_daily.csv")
    ddd = set(rets.loc[rets.symbol == "DDD", "trade_date"])
    assert gap_day not in ddd and next_day not in ddd  # no 2-day move disguised as a 1-day return


def test_large_move_flagged_and_kept(fixture_run):
    root, _ = fixture_run
    moves = read(root, "reports/tables/dq_extreme_moves.csv")
    bbb = moves[moves.symbol == "BBB"]
    assert (bbb.adj_return.round(2) == -0.22).any()
    rets = read(root, "data/processed/returns_daily.csv")
    assert (rets.loc[rets.symbol == "BBB", "ret_total"].round(4) == -0.22).any()


def test_split_already_adjusted_recognised(fixture_run):
    root, _ = fixture_run
    sp = read(root, "reports/tables/dq_splits.csv")
    assert len(sp) == 1 and not sp.looks_unadjusted.iloc[0]


def test_adj_close_matches_dividend_rebuild_in_fixture(fixture_run):
    root, _ = fixture_run
    c = read(root, "reports/tables/dq_adjclose_vs_dividends.csv").set_index("symbol")
    assert c.loc["CCC", "max_abs_diff"] < 1e-8  # fixture builds Adj Close exactly from dividends


def test_risk_free_carried_forward_without_look_ahead(fixture_run):
    root, _ = fixture_run
    rf = read(root, "data/processed/risk_free_daily.csv")
    assert rf.rate_pct.notna().all()
    assert rf.loc[rf.trade_date < "2023-07-01", "rate_pct"].eq(4.5).all()  # 5.25 only from July: no look-ahead


def test_returns_use_adj_close(fixture_run):
    root, _ = fixture_run
    p = read(root, "data/processed/prices_daily.csv")
    r = read(root, "data/processed/returns_daily.csv")
    ccc = p[p.symbol == "CCC"].sort_values("trade_date").reset_index(drop=True)
    expected = ccc.adj_close.iloc[1] / ccc.adj_close.iloc[0] - 1
    got = r[(r.symbol == "CCC")].sort_values("trade_date").ret_total.iloc[0]
    assert got == pytest.approx(expected, rel=1e-7)  # prices CSV keeps 10 significant digits
