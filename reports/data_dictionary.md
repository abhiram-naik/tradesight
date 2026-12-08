# Data dictionary

Units: prices in US dollars; returns and rates as decimal fractions (0.05 = 5%) unless the column name ends in `_pct`; dates as `YYYY-MM-DD` (NYSE trading dates). Files under `data/` are git-ignored (Yahoo terms); files under `reports/tables/` are committed.

## 1. Raw layer: `data/raw/` (not committed)

| File | Grain | Columns |
|---|---|---|
| `prices/<SYMBOL>.csv` (24 files) | symbol × session | Date, Open, High, Low, Close (split-adjusted), Adj Close (split- and dividend-adjusted), Volume, Dividends (cash per share on the ex-date), Stock Splits (ratio, 0 = none), Capital Gains (only in the ETF file, SPY) |
| `risk_free/DTB3.csv` | calendar day | observation_date, DTB3 (% per year; "." = not published) |
| `MANIFEST.json` | one per snapshot | retrieval time (UTC), library versions, request parameters, SHA-256 of every file |

## 2. Processed layer: `data/processed/` (not committed, rebuilt by `python -m src.pipeline --no-db`)

### stocks.csv (24 rows)
| Column | Type | Description |
|---|---|---|
| symbol | text | Ticker (^GSPC for the index) |
| company_name | text | From the S&P 500 constituents list |
| sector | text | GICS sector; "Benchmark" for SPY and ^GSPC |
| sub_industry | text | GICS sub-industry (for benchmarks: total_return / price_return) |
| headquarters | text | City, state |
| asset_type | text | `stock` or `benchmark` |

### calendar.csv (2,514 rows): one row per NYSE session, from SPY
| Column | Type | Description |
|---|---|---|
| trade_date | date | Session date (key) |
| trading_day_index | int | 1 = 2016-01-04 |
| year, quarter, month | int | Calendar parts |
| year_month, year_quarter | text | e.g. 2020-03, 2020-Q1 |
| weekday | text | Monday … Friday |
| iso_week | int | ISO week number |
| is_month_end, is_month_start, is_quarter_start | bool | First / last session of the period |
| calendar_days_since_prev | int | Calendar days since the previous session (1 on a normal day, 3 after a weekend) |

### prices_daily.csv (60,336 rows): symbol × session
| Column | Type | Description |
|---|---|---|
| symbol, trade_date | key | |
| open, high, low, close | float | Split-adjusted prices |
| adj_close | float | Split- and dividend-adjusted close (total-return price) |
| volume | int | Shares traded |
| dividends | float | Cash dividend per share on the ex-date |
| stock_splits | float | Split ratio on the split date (0 = none; fractional = spin-off) |
| capital_gains | float | Always 0 for these symbols |
| quality_flags | text | Semicolon list of failed rules (empty here) |
| usable_for_returns | bool | False if the row must not be used for returns (none here) |

### returns_daily.csv (60,312 rows)
| Column | Type | Description |
|---|---|---|
| symbol, trade_date | key | |
| ret_total | float | adj_close_t / adj_close_{t−1} − 1 |
| ret_price | float | close_t / close_{t−1} − 1 |
| log_ret_total | float | ln(1 + ret_total) |

### risk_free_daily.csv (2,514 rows)
| Column | Type | Description |
|---|---|---|
| trade_date | date | Session |
| rate_pct | float | DTB3 in % per year (latest value on or before the date) |
| rate_carried_forward | bool | True when DTB3 was not published that day |
| rf_daily | float | (1 + rate_pct/100)^(1/252) − 1 |

### daily_technicals.csv (60,336 rows)
| Column | Type | Description |
|---|---|---|
| symbol, trade_date | key | |
| adj_close, close, volume, ret_total | | As above |
| sma_20, sma_50, sma_200 | float | Moving average of adj_close; blank until the window is full |
| rolling_252d_return | float | adj_close_t / adj_close_{t−252} − 1 |
| rolling_63d_vol_ann | float | Standard deviation of the last 63 returns × √252 |
| volume_z_60d | float | Volume z-score against the previous 60 sessions |
| drawdown | float | adj_close / running max(adj_close) − 1, since 2016-01-04 |

### sector_returns_daily.csv (27,643 rows)
sector, trade_date, ret_total (mean of member stocks' returns), n_stocks (members with a return that day).

### weekly_returns.csv (12,528 rows)
symbol, week_ending (Friday), return (compounded).

### portfolio_values_daily.csv (5,028 rows): portfolio × session
| Column | Type | Description |
|---|---|---|
| portfolio | text | `quarterly` or `buy_and_hold` |
| trade_date | date | |
| holdings_value | float | Σ shares × close |
| cash | float | Uninvested cash including dividends |
| total_value | float | holdings_value + cash |
| dividends_received | float | Dividends credited that day |
| fees | float | Commissions that day (0) |
| is_rebalance | bool | Trades happened that day |
| stale_prices | int | Positions valued at an earlier close (0 here) |
| daily_return | float | total_value_t / total_value_{t−1} − 1 |
| cumulative_return | float | total_value_t / 100,000 − 1 |

### portfolio_holdings_daily.csv (110,616 rows)
portfolio, trade_date, symbol, shares, close, market_value (shares × close), weight (market_value / total_value), price_is_stale.

### portfolio_contributions_daily.csv (110,572 rows)
portfolio, trade_date, symbol, pnl (shares at previous close × (Δclose + dividend), dollars), contribution (pnl / previous total value), sector.

## 3. Analytical tables: `reports/tables/` (committed)

| File | Rows | Grain and contents |
|---|---:|---|
| stock_metrics.csv | 24 | Per symbol, full period: trading_days, total_return, annualized_return, avg_daily_return, daily_volatility, annualized_volatility, sharpe_ratio, max_drawdown with mdd_peak / trough / recovery dates, beta_vs_spy, var_95_1d, cvar_95_1d, best and worst day, pct_positive_days, average volume and dollar volume, total_volume, company_name, sector, asset_type, return_rank, sharpe_rank |
| sector_metrics.csv | 11 | Same metrics per sector basket, plus n_stocks and return_rank |
| portfolio_metrics.csv | 4 | Same metrics for both portfolios and both benchmarks, plus start/end value, dividends, fees, average cash weight, number of transactions, VaR in dollars, excess return vs SPY, and the Adj Close cross-check |
| yearly_metrics.csv | 240 | symbol × year: return, annualized_volatility, max_drawdown |
| market_yearly_spy.csv | 10 | SPY by year |
| monthly_returns.csv | 2,880 | symbol × month: return, prev_month_return, mom_change_pp |
| quarterly_returns.csv | 960 | symbol × quarter: return |
| sector_quarterly_returns.csv | 440 | sector × quarter: return, rank_in_quarter |
| correlation_matrix.csv / correlation_long.csv | 23 / 529 | Correlation of daily returns (wide and long) |
| volume_anomalies.csv | 820 | Stock-days with volume_z_60d ≥ 4, with that day's return |
| portfolio_transactions.csv | 843 | Every simulated trade: id, portfolio, date, symbol, BUY/SELL, shares, price, gross amount, commission, cash after |
| portfolio_final_allocation_*.csv | 22 each | Holdings on 2025-12-31 with sector |
| portfolio_contribution_by_stock.csv / _by_sector.csv | 44 / 22 | Profit in dollars and share of total profit |
| portfolio_vs_benchmark_monthly.csv | 480 | series × month: return, growth_of_1 (portfolios, SPY, ^GSPC) |
| dq_*.csv | various | Data-quality checks (see methodology section 3) |
| reconciliation_python_vs_sql.csv | 21 | One row per check: rows compared, max absolute / relative difference, passed |
| reconciliation_powerbi_vs_python.csv | 539 | One row per value read from the dashboard: displayed value, Python value, tolerance, passed |
| run_summary.json | 1 | Universe size and date range of the run |

## 4. PostgreSQL schema `tradesight` (`sql/schema.sql`)

| Table | Primary key | Main columns and constraints |
|---|---|---|
| sectors | sector_id | sector_name UNIQUE |
| stocks | symbol | company_name, sector_id → sectors, sub_industry, headquarters, asset_type CHECK (stock, benchmark) |
| benchmarks | symbol → stocks | description, return_kind CHECK (total_return, price_return), is_primary |
| trading_calendar | trade_date | trading_day_index UNIQUE, year, quarter, month, year_month, year_quarter, weekday, iso_week, month/quarter flags, calendar_days_since_prev |
| daily_prices | (symbol, trade_date) | open, high, low, close NUMERIC(14,6), adj_close NUMERIC(18,10), volume BIGINT ≥ 0, quality_flags; CHECK close and adj_close > 0; foreign keys to stocks and trading_calendar; index on trade_date |
| corporate_actions | (symbol, action_date, action_type) | action_type CHECK (dividend, split, capital_gain), value (USD per share or ratio) |
| risk_free_rates | trade_date | rate_pct, rf_daily, rate_carried_forward |
| daily_returns | (symbol, trade_date) | ret_total, ret_price, log_ret_total (loaded from Python for comparison); index on trade_date |
| portfolios | portfolio_id | description, initial_cash, commission_usd, is_hypothetical |
| portfolio_transactions | (portfolio_id, transaction_id) |  trade_date, symbol, side CHECK (BUY, SELL), shares > 0, price, gross_amount, commission, cash_after |
| portfolio_holdings | (portfolio_id, trade_date, symbol) | shares, close, market_value, weight |
| portfolio_values | (portfolio_id, trade_date) | holdings_value, cash (CHECK ≥ 0), total_value, dividends_received, fees, is_rebalance, daily_return (NULL on day one) |
| calculated_metrics | (entity_type, entity_id, metric_name, period_start, period_end) | value, source; Python's headline metrics for side-by-side queries |

Views (`sql/views.sql`): v_daily_returns_sql, v_returns_clean, v_prices_enriched, v_monthly_returns, v_sector_daily_returns, v_stock_risk_metrics, v_volume_zscores, v_portfolio_latest_allocation, v_portfolio_returns_sql. Queries Q01–Q17 are in `sql/analytical_queries.sql`; their outputs are in `reports/sql_results/`.

## 5. Excel and Power BI

- Excel sheets and formulas: `excel/EXCEL_GUIDE.md`.
- Power BI tables and relationships: `powerbi/data_model.md`; measures: `powerbi/dax_measures.md`.
