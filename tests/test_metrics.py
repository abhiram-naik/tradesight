"""Hand-checked test cases for every metric formula (independent of market data)."""
import math

import numpy as np
import pandas as pd
import pytest

from src.analytics import metrics as m

D = pd.bdate_range("2024-01-01", periods=6)
PRICES = pd.Series([100.0, 110.0, 99.0, 99.0, 108.9, 89.298], index=D)
# returns: +10%, -10%, 0%, +10%, -18%
R = pd.Series([0.10, -0.10, 0.0, 0.10, -0.18], index=D[1:])


def test_simple_returns_hand_computed():
    pd.testing.assert_series_equal(m.simple_returns(PRICES), R, check_exact=False, rtol=1e-12, check_names=False)


def test_simple_returns_rejects_non_positive():
    with pytest.raises(ValueError):
        m.simple_returns(pd.Series([1.0, 0.0, 2.0]))


def test_total_return_compounds():
    # 1.1*0.9*1.0*1.1*0.82 - 1 = -0.107038
    assert m.total_return(R) == pytest.approx(1.1 * 0.9 * 1.1 * 0.82 - 1, abs=1e-12)
    assert m.total_return(R) == pytest.approx(PRICES.iloc[-1] / PRICES.iloc[0] - 1, abs=1e-12)


def test_annualized_return_one_year_is_total_return():
    r = pd.Series([0.001] * 252)
    assert m.annualized_return(r) == pytest.approx(1.001 ** 252 - 1, rel=1e-12)


def test_annualized_return_half_year_scales_geometrically():
    r = pd.Series([0.001] * 126)
    assert m.annualized_return(r) == pytest.approx((1.001 ** 126) ** 2 - 1, rel=1e-12)


def test_annualized_volatility_sample_std():
    expected = np.std(R.to_numpy(), ddof=1) * math.sqrt(252)
    assert m.annualized_volatility(R) == pytest.approx(expected, rel=1e-12)


def test_sharpe_zero_vol_guard():
    assert math.isnan(m.sharpe_ratio(pd.Series([0.01, 0.01, 0.01])))


def test_sharpe_hand_computed_with_rf_series():
    rf = pd.Series(0.0001, index=R.index)
    ex = R - 0.0001
    expected = ex.mean() / ex.std(ddof=1) * math.sqrt(252)
    assert m.sharpe_ratio(R, rf) == pytest.approx(expected, rel=1e-12)


def test_sharpe_requires_aligned_rf():
    with pytest.raises(ValueError):
        m.sharpe_ratio(R, pd.Series(0.0, index=R.index[:2]))


def test_max_drawdown_hand_computed():
    dd = m.max_drawdown(R)
    # wealth: 1, 1.1, 0.99, 0.99, 1.089, 0.89298 -> peak 1.1, trough 0.89298
    assert dd.max_drawdown == pytest.approx(0.89298 / 1.1 - 1, abs=1e-12)
    assert dd.peak_date == D[1] and dd.trough_date == D[5] and dd.recovery_date is None


def test_max_drawdown_counts_first_day_loss():
    dd = m.max_drawdown(pd.Series([-0.2, 0.1], index=D[:2]))
    assert dd.max_drawdown == pytest.approx(-0.2)
    assert dd.peak_date is None  # peak is the starting capital, before the first date


def test_max_drawdown_from_values_matches_returns_version():
    a = m.max_drawdown_from_values(PRICES)
    b = m.max_drawdown(R)
    assert a.max_drawdown == pytest.approx(b.max_drawdown, abs=1e-12)
    assert a.trough_date == b.trough_date


def test_max_drawdown_recovery_date():
    v = pd.Series([100, 120, 90, 110, 125], index=pd.bdate_range("2024-01-01", periods=5), dtype=float)
    dd = m.max_drawdown_from_values(v)
    assert dd.max_drawdown == pytest.approx(-0.25)
    assert dd.recovery_date == v.index[4]


def test_beta_of_scaled_series_is_scale():
    b = pd.Series([0.01, -0.02, 0.015, 0.003, -0.007])
    assert m.beta(2 * b, b) == pytest.approx(2.0, rel=1e-12)
    assert m.beta(b * 0 + 0.01, b) == pytest.approx(0.0, abs=1e-15)


def test_beta_aligns_on_common_dates_only():
    b = pd.Series([0.01, -0.02, 0.015, 0.003], index=D[:4])
    a = pd.Series([0.02, -0.04, 0.03], index=D[:3])
    assert m.beta(a, b) == pytest.approx(2.0, rel=1e-12)


def test_beta_zero_variance_benchmark_is_nan():
    assert math.isnan(m.beta(pd.Series([0.1, 0.2, 0.3]), pd.Series([0.0, 0.0, 0.0])))


def test_historical_var_linear_interpolation():
    r = pd.Series(np.arange(1, 101) / 1000.0 - 0.05)  # -0.049 .. 0.050
    # 5th percentile, linear: position 0.05*99 = 4.95 -> between -0.045 and -0.044
    expected = -(-0.045 + 0.95 * 0.001)
    assert m.historical_var(r, 0.95) == pytest.approx(expected, abs=1e-12)


def test_cvar_is_at_least_var():
    rng = np.random.default_rng(7)
    r = pd.Series(rng.normal(0, 0.01, 1000))
    assert m.historical_cvar(r) >= m.historical_var(r)


def test_period_returns_compound_within_month():
    idx = pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"])
    r = pd.Series([0.1, 0.1, -0.5, 0.2], index=idx)
    out = m.period_returns(r, "ME")
    assert out.iloc[0] == pytest.approx(1.1 * 1.1 - 1)
    assert out.iloc[1] == pytest.approx(0.5 * 1.2 - 1)


def test_sma_needs_full_window():
    s = pd.Series([1.0, 2, 3, 4])
    out = m.sma(s, 3)
    assert out.isna().sum() == 2 and out.iloc[2] == 2.0 and out.iloc[3] == 3.0


def test_rolling_return_uses_only_past():
    s = pd.Series([100.0, 110, 121])
    out = m.rolling_return(s, 2)
    assert math.isnan(out.iloc[1]) and out.iloc[2] == pytest.approx(0.21)


def test_volume_zscore_excludes_today():
    v = pd.Series([10.0, 12, 10, 12, 100])
    z = m.volume_zscore(v, window=4)
    prev = np.array([10.0, 12, 10, 12])
    assert z.iloc[4] == pytest.approx((100 - prev.mean()) / prev.std(ddof=1))
    assert z.iloc[:4].isna().all()


def test_rf_conversion_round_trip():
    d = m.rf_annual_to_daily(pd.Series([5.0]))
    assert (1 + d.iloc[0]) ** 252 - 1 == pytest.approx(0.05, rel=1e-12)
