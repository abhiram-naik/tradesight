# Python vs SQL reconciliation

Tolerance: |python - sql| <= 1e-07 + 1e-07 x |python|. Python reads the processed CSVs; SQL recomputes from `daily_prices.adj_close` inside PostgreSQL (`sql/views.sql`).

| check                   | metric                |   rows_compared |   rows_missing_one_side |   max_abs_diff |   max_rel_diff | passed   |
|:------------------------|:----------------------|----------------:|------------------------:|---------------:|---------------:|:---------|
| daily returns           | ret_total             |           60312 |                       0 |       9.54e-10 |       7.94e-05 | True     |
| daily returns           | ret_price             |           60312 |                       0 |       7.20e-08 |       5.50e-04 | True     |
| stock risk metrics      | trading_days          |              24 |                       0 |       0.00e+00 |       0.00e+00 | True     |
| stock risk metrics      | total_return          |              24 |                       0 |       4.22e-09 |       1.07e-09 | True     |
| stock risk metrics      | annualized_return     |              24 |                       0 |       5.97e-11 |       1.11e-09 | True     |
| stock risk metrics      | avg_daily_return      |              24 |                       0 |       5.51e-13 |       5.50e-10 | True     |
| stock risk metrics      | daily_volatility      |              24 |                       0 |       1.72e-11 |       1.01e-09 | True     |
| stock risk metrics      | annualized_volatility |              24 |                       0 |       2.44e-10 |       9.00e-10 | True     |
| stock risk metrics      | sharpe_ratio          |              24 |                       0 |       3.89e-10 |       6.75e-10 | True     |
| stock risk metrics      | max_drawdown          |              24 |                       0 |       5.74e-10 |       2.42e-09 | True     |
| stock risk metrics      | beta_vs_spy           |              24 |                       0 |       1.06e-09 |       1.76e-09 | True     |
| stock risk metrics      | var_95_1d             |              24 |                       0 |       3.57e-10 |       1.36e-08 | True     |
| monthly returns         | monthly_return        |            2880 |                       0 |       9.22e-10 |       1.00e+00 | True     |
| sector daily returns    | ret_total             |           27643 |                       0 |       7.35e-10 |       4.26e-04 | True     |
| sector daily returns    | n_stocks              |           27643 |                       0 |       0.00e+00 |       0.00e+00 | True     |
| volume z-scores (60d)   | volume_z_60d          |           60336 |                       0 |       1.07e-08 |       4.31e-09 | True     |
| moving averages         | sma_20                |           60336 |                       0 |       5.00e-07 |       5.00e-10 | True     |
| moving averages         | sma_50                |           60336 |                       0 |       5.00e-07 |       4.95e-10 | True     |
| moving averages         | sma_200               |           60336 |                       0 |       5.00e-07 |       4.97e-10 | True     |
| moving averages         | rolling_252d_return   |           60336 |                       0 |       4.99e-10 |       4.97e-10 | True     |
| portfolio daily returns | daily_return          |            5028 |                       0 |       9.57e-10 |       3.01e-04 | True     |
