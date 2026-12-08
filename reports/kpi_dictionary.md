# KPI dictionary

Every KPI in TradeSight is defined once here and traced through all four tools. Each entry has the same ten fields:

1. **Definition**: what it measures, in plain words.
2. **Business question**: what decision or question it answers.
3. **Formula**: the exact calculation.
4. **Unit and display**: unit, sign convention and how it is shown.
5. **Inputs**: the source columns.
6. **Python**: the function in `src/` that is the reference implementation.
7. **SQL**: the PostgreSQL view or query (`sql/`).
8. **Excel**: the sheet and formula in `excel/TradeSight_Excel_Report.xlsx`.
9. **Power BI**: the DAX measure (`powerbi/dax_measures.md`).
10. **Validation and caveats**: how it was cross-checked, and its limits.

**Conventions used by every KPI.** Daily returns are simple returns on Yahoo's Adj Close (which includes dividends), r_t = P_t / P_{t−1} − 1. A return is only computed when the same symbol traded on the previous session. Multi-period returns compound daily returns. A year has 252 trading days. Standard deviations are sample standard deviations (n − 1). The risk-free rate is the 3-month T-bill (FRED DTB3), converted to a daily rate (1 + r)^(1/252) − 1 and joined to each session with the latest value on or before that date. Percentiles use linear interpolation (numpy default = PostgreSQL `PERCENTILE_CONT` = Excel `PERCENTILE.INC` = DAX `PERCENTILEX.INC`). Reconciliation results: Python vs SQL 21/21 checks, Excel vs Python 246/246, Power BI vs Python 539/539 (`reports/reconciliation.md`).

---

## 1. Daily total return

| Field | Value |
|---|---|
| Definition | One-day percentage change in a stock's value including dividends. |
| Business question | How much did holding the stock earn or lose today? Every other KPI is built from it. |
| Formula | r_t = AdjClose_t / AdjClose_{t−1} − 1 |
| Unit and display | Decimal fraction, shown as % with 2 decimals. |
| Inputs | `prices_daily.adj_close` (Yahoo Adj Close) |
| Python | `metrics.simple_returns`; table built in `cleaning/clean.build_returns` → `data/processed/returns_daily.csv` (`ret_total`) |
| SQL | view `v_daily_returns_sql` (`adj_close / LAG(adj_close) OVER (PARTITION BY symbol ORDER BY trade_date) − 1`) |
| Excel | `Cleaned Market Data` column "Daily Return (Excel)" and the `Daily Returns` sheet |
| Power BI | column `Returns[ret_total]`; measure `Stock Daily Return` = `AVERAGE(Returns[ret_total])` |
| Validation and caveats | 60,312 returns identical in Python and SQL (max difference 9.5e-10). Adj Close back-adjusts with the factor (1 − D/C_prev), so it equals reinvesting dividends at the ex-date close. |

## 2. Daily price return

| Field | Value |
|---|---|
| Definition | One-day change in the split-adjusted close, without dividends. |
| Business question | How much of the return came from the price alone? |
| Formula | Close_t / Close_{t−1} − 1 |
| Unit and display | % |
| Inputs | `prices_daily.close` (already split-adjusted by Yahoo) |
| Python | `clean.build_returns` → `returns_daily.ret_price` |
| SQL | `v_daily_returns_sql.ret_price` |
| Excel | not used |
| Power BI | `Returns[ret_price]` (loaded, not on a page) |
| Validation and caveats | 60,312 rows match SQL (max difference 7.2e-8). Used to show the dividend effect (SPY vs ^GSPC). |

## 3. Total return (cumulative)

| Field | Value |
|---|---|
| Definition | The overall gain over a period with dividends reinvested. |
| Business question | Which stocks, sectors or strategies made the most money over the window? |
| Formula | R = ∏(1 + r_t) − 1 over the days in the window |
| Unit and display | %, 1 decimal |
| Inputs | daily total returns |
| Python | `metrics.total_return` → `stock_metrics.total_return`, `sector_metrics`, `portfolio_metrics` |
| SQL | `v_stock_risk_metrics.total_return` (`EXP(SUM(LN(1 + r))) − 1`); query Q01 |
| Excel | `Stock Performance!H` (last ÷ first Adj Close − 1) and `Risk Metrics!H` (array `PRODUCT(1 + range) − 1`) |
| Power BI | `Stock Total Return`, `Benchmark Total Return`, `Portfolio Total Return` (`PRODUCTX(t, 1 + [@r]) − 1`) |
| Validation and caveats | Python vs SQL max difference 4.2e-9; Excel 2 × 22 checks pass; Power BI 187 displayed values match. For a multi-stock selection in Power BI the basket is equal-weight and rebalanced daily. |

## 4. Annualised return (CAGR)

| Field | Value |
|---|---|
| Definition | The constant yearly rate that would produce the same total return. |
| Business question | How do periods of different lengths compare on a yearly basis? |
| Formula | (1 + R)^(252 / n) − 1, n = number of daily returns |
| Unit and display | %, 2 decimals |
| Inputs | total return, number of returns |
| Python | `metrics.annualized_return` |
| SQL | `v_stock_risk_metrics.annualized_return` (`POWER(1 + total_return, 252.0 / trading_days) − 1`) |
| Excel | `Stock Performance!I` = `(1 + H)^(252 / (COUNTIFS(symbol) − 1)) − 1` |
| Power BI | `… Annualized Return` (`g ^ (252 / n) − 1`) |
| Validation and caveats | Python vs SQL 6.0e-11; Excel 22 checks; Power BI 38 values. Uses trading days, not calendar days (query Q16 shows 250–252 sessions a year). |

## 5. Annualised volatility

| Field | Value |
|---|---|
| Definition | How much returns swing around their average, scaled to a year. |
| Business question | How risky (bumpy) was the stock or portfolio? |
| Formula | stdev(r, n − 1) × √252 |
| Unit and display | %, 2 decimals |
| Inputs | daily total returns |
| Python | `metrics.annualized_volatility` |
| SQL | `STDDEV_SAMP(ret_total) * SQRT(252)` in `v_stock_risk_metrics`; query Q05 |
| Excel | `Risk Metrics!C` = `STDEV.S(range) * SQRT(252)` |
| Power BI | `… Annualized Volatility` (`STDEVX.S(t, [@r]) * SQRT(252)`) |
| Validation and caveats | Python vs SQL 2.4e-10; Excel 22 checks; Power BI 59 values. Assumes returns are independent from day to day; it understates risk when volatility clusters (see the rolling volatility chart). |

## 6. Sharpe ratio

| Field | Value |
|---|---|
| Definition | Return earned above cash per unit of volatility. |
| Business question | Was the extra risk paid for? Which holdings gave the best risk-adjusted return? |
| Formula | mean(r_t − rf_t) / stdev(r_t − rf_t) × √252 |
| Unit and display | ratio, 3 decimals |
| Inputs | daily total returns, `risk_free_daily.rf_daily` on the same dates |
| Python | `metrics.sharpe_ratio` |
| SQL | `AVG(excess) / NULLIF(STDDEV_SAMP(excess), 0) * SQRT(252)` in `v_stock_risk_metrics`; query Q13 |
| Excel | `Risk Metrics!D` array formula `AVERAGE(r − rf) / STDEV.S(r − rf) * SQRT(252)` |
| Power BI | `… Sharpe Ratio` (`AVERAGEX(x, [@ex]) / STDEVX.S(x, [@ex]) * SQRT(252)`) |
| Validation and caveats | Python vs SQL 3.9e-10; Excel 22 checks; Power BI 38 values. Returns blank when the excess-return volatility is 0. Penalises upside and downside volatility equally. |

## 7. Maximum drawdown

| Field | Value |
|---|---|
| Definition | The largest fall from a previous peak to a later low. |
| Business question | What is the worst loss an investor who bought at the top would have sat through? |
| Formula | W_t = ∏(1 + r); MDD = min_t (W_t / max(1, max_{s≤t} W_s) − 1). The starting wealth of 1.0 counts as a peak. |
| Unit and display | negative %, 1 decimal |
| Inputs | daily total returns (stocks, sectors, benchmark) or portfolio value |
| Python | `metrics.max_drawdown` (returns) and `max_drawdown_from_values` (portfolio), with peak, trough and recovery dates |
| SQL | `v_stock_risk_metrics.max_drawdown` (running `MAX() OVER` of the wealth index, floored at 1.0) |
| Excel | `Drawdown Helper` sheet (wealth, running peak, drawdown per day) and `Risk Metrics!E` = `MIN(drawdown column)` |
| Power BI | `… Max Drawdown` (running sum of `LN(1 + r)`, running peak floored at 0, `MIN(EXP(cum − peak) − 1)`); `Max Drawdown 2016-2025` for the static column |
| Validation and caveats | Python vs SQL 5.7e-10; Excel 22 checks; Power BI 26 values (plus 12 static values). Drawdown charts measure from the running peak since January 2016. The DAX measure is O(n²) and slow on long windows. |

## 8. Beta

| Field | Value |
|---|---|
| Definition | How much a stock moves for each 1% move in the benchmark. |
| Business question | How sensitive is the holding to the overall market? |
| Formula | cov(r_asset, r_bench) / var(r_bench), n − 1, on dates where both have a return |
| Unit and display | ratio, 3 decimals |
| Inputs | daily total returns of the asset and of SPY (or ^GSPC in Power BI) |
| Python | `metrics.beta` → `beta_vs_spy` |
| SQL | `COVAR_SAMP(ret_total, spy_ret) / NULLIF(VAR_SAMP(spy_ret), 0)` |
| Excel | `Risk Metrics!F` = `COVARIANCE.S(r, SPY) / VAR.S(SPY)` |
| Power BI | `Stock Beta`, `Portfolio Beta` (benchmark from the slicer) |
| Validation and caveats | Python vs SQL 1.1e-9; Excel 22 checks; Power BI 47 values. Beta assumes a linear relationship and changes over time. |

## 9. Historical VaR 95% (1 day)

| Field | Value |
|---|---|
| Definition | The daily loss that was exceeded on only 5% of days. |
| Business question | On a bad (1-in-20) day, how much could the position lose? |
| Formula | VaR = −percentile(r, 5%), linear interpolation |
| Unit and display | positive % of value, 2 decimals; in dollars = VaR × value |
| Inputs | daily total returns |
| Python | `metrics.historical_var` → `var_95_1d` (and `var_95_1d_usd_on_end_value` for the portfolio) |
| SQL | `−PERCENTILE_CONT(0.05) WITHIN GROUP (ORDER BY ret_total)` |
| Excel | `Risk Metrics!G` = `−PERCENTILE.INC(range, 0.05)` |
| Power BI | `… VaR 95` (`−PERCENTILEX.INC(t, [@r], 0.05)`) |
| Validation and caveats | Python vs SQL 3.6e-10; Excel 22 checks; Power BI 24 values. Historical, not normal-distribution VaR, because returns are fat-tailed (SPY: 34 days beyond 3σ vs about 7 expected). Says nothing about the size of losses beyond it. |

## 10. CVaR 95% (expected shortfall)

| Field | Value |
|---|---|
| Definition | The average loss on the worst 5% of days. |
| Business question | When a bad day happens, how bad is it on average? |
| Formula | −mean(r_t where r_t ≤ 5th percentile) |
| Unit and display | positive %, 2 decimals |
| Inputs | daily total returns |
| Python | `metrics.historical_cvar` → `cvar_95_1d` |
| SQL | not computed (VaR only) |
| Excel | not computed |
| Power BI | `… CVaR 95` |
| Validation and caveats | Power BI 13 values match Python. Based on about 126 days over 10 years, so it is noisier than VaR. |

## 11. Period returns (weekly, monthly, quarterly, yearly)

| Field | Value |
|---|---|
| Definition | Total return inside each calendar period. |
| Business question | Which months, quarters or years were good or bad, and how did leadership rotate? |
| Formula | ∏(1 + r_t) − 1 over the trading days of the period |
| Unit and display | % |
| Inputs | daily total returns, trading calendar |
| Python | `metrics.period_returns` → `weekly_returns.csv`, `monthly_returns.csv`, `quarterly_returns.csv`, `yearly_metrics.csv`, `sector_quarterly_returns.csv` |
| SQL | `v_monthly_returns` (`EXP(SUM(LN(1 + r)))`); queries Q02, Q03, Q08, Q15 |
| Excel | `Monthly Returns` (from `Month-End Prices`), pivot on `Sector Pivot`, year rows with array `PRODUCT(1 + range) − 1` |
| Power BI | `… Total Return` evaluated per year / quarter on matrix rows |
| Validation and caveats | Monthly returns: 2,880 rows match SQL. Power BI year and quarter matrices: 190 values match. |

## 12. Month-over-month change

| Field | Value |
|---|---|
| Definition | The difference between this month's return and last month's. |
| Business question | Is momentum improving or fading? |
| Formula | return_m − return_{m−1}, in percentage points |
| Unit and display | percentage points |
| Inputs | monthly returns |
| Python | `monthly_returns.mom_change_pp` |
| SQL | query Q09 (`LAG() OVER (PARTITION BY symbol ORDER BY year_month)`) |
| Excel | not computed (the `Stock Performance` explorer shows each month's return) |
| Power BI | not on a page |
| Validation and caveats | Python and SQL use the same monthly returns (reconciled). |

## 13. Excess return vs benchmark

| Field | Value |
|---|---|
| Definition | How far a stock or portfolio was ahead of or behind the benchmark. |
| Business question | Did it beat simply buying the index? |
| Formula | R_asset − R_benchmark over the same window |
| Unit and display | percentage points, signed |
| Inputs | total returns |
| Python | `portfolio_metrics.excess_total_return_vs_spy`; `market_yearly_spy` |
| SQL | queries Q10, Q15 |
| Excel | `KPI Summary` row "Excess total return vs SPY" = portfolio − SPY total return |
| Power BI | `Excess Return vs Benchmark`, `Portfolio Excess vs Benchmark` |
| Validation and caveats | Power BI 25 values match. Comparing a total-return series with ^GSPC (no dividends) flatters the asset by about 1.9 points a year (SPY 14.92% vs ^GSPC 13.06% a year). |

## 14. Moving averages (SMA 20 / 50 / 200) and crossovers

| Field | Value |
|---|---|
| Definition | Average Adj Close over the previous 20, 50 or 200 sessions. |
| Business question | Is the trend up or down? When did a stock's 50-day average cross its 200-day? |
| Formula | mean of the last k adjusted closes; blank until k observations exist |
| Unit and display | price, 2 decimals |
| Inputs | `adj_close` |
| Python | `metrics.sma` → `daily_technicals.sma_20/50/200` |
| SQL | `v_prices_enriched` (`AVG() OVER (ROWS BETWEEN k−1 PRECEDING AND CURRENT ROW)` with a `COUNT() = k` guard); crossovers in Q06 |
| Excel | not computed |
| Power BI | `SMA 50`, `SMA 200` (loaded; not on a page) |
| Validation and caveats | 60,336 rows per average match SQL (max 5e-7 from NUMERIC rounding of prices). Lagging indicator, not a forecast. |

## 15. Rolling 252-day return

| Field | Value |
|---|---|
| Definition | The trailing one-year return on each day. |
| Business question | What has the stock returned over the last year, at any point in time? |
| Formula | AdjClose_t / AdjClose_{t−252} − 1 |
| Unit and display | % |
| Inputs | `adj_close` |
| Python | `metrics.rolling_return` → `daily_technicals.rolling_252d_return` |
| SQL | `v_prices_enriched.rolling_252d_return` (`LAG(adj_close, 252)`); query Q07 |
| Excel | not computed |
| Power BI | `Technicals[rolling_252d_return]` (loaded) |
| Validation and caveats | 60,336 rows match SQL. |

## 16. Rolling 63-day volatility

| Field | Value |
|---|---|
| Definition | Annualised volatility over the previous quarter (63 sessions). |
| Business question | Is risk rising or falling right now? |
| Formula | stdev(last 63 returns) × √252 |
| Unit and display | % |
| Inputs | daily total returns |
| Python | `build_analytics` → `daily_technicals.rolling_63d_vol_ann` |
| SQL | not computed |
| Excel | not computed |
| Power BI | `Rolling 63d Volatility` (average across the selected stocks) |
| Validation and caveats | Shown on the Risk page. With several stocks selected the chart averages their volatilities, which is not the volatility of the basket. |

## 17. Volume z-score (60 days)

| Field | Value |
|---|---|
| Definition | How unusual today's trading volume is compared with the previous 60 sessions. |
| Business question | Which days had abnormal trading activity, and did they coincide with big price moves? |
| Formula | (V_t − mean(V_{t−60..t−1})) / stdev(V_{t−60..t−1}); excludes today, so no look-ahead |
| Unit and display | standard deviations, 1 decimal; anomaly when ≥ 4 |
| Inputs | `volume` |
| Python | `metrics.volume_zscore` → `daily_technicals.volume_z_60d`, `volume_anomalies.csv` |
| SQL | `v_volume_zscores`; query Q11 |
| Excel | not computed |
| Power BI | `VolumeAnomalies` table (loaded) |
| Validation and caveats | 60,336 rows match SQL (max 1.1e-8). Volume is not normally distributed, so the z-score is a ranking tool, not a probability. |

## 18. Average daily volume and dollar volume

| Field | Value |
|---|---|
| Definition | Average shares traded per day, and average value traded (shares × close). |
| Business question | How liquid is each stock and sector? |
| Formula | mean(volume); mean(volume × close) |
| Unit and display | shares; US dollars |
| Inputs | `volume`, `close` |
| Python | `stock_metrics.avg_daily_volume`, `avg_daily_dollar_volume` |
| SQL | query Q04 |
| Excel | `Stock Performance!K` and `!L` (`AVERAGEIFS`), `Sector Analysis!H` (`SUMIFS`) |
| Power BI | `Avg Daily Volume` |
| Validation and caveats | Excel 22 checks for average volume. Share volume is not comparable across stocks with very different prices; use dollar volume. |

## 19. Correlation of daily returns

| Field | Value |
|---|---|
| Definition | How closely two stocks' daily returns move together (−1 to +1). |
| Business question | How much diversification does holding both stocks give? |
| Formula | Pearson correlation of daily returns on shared dates |
| Unit and display | ratio, 2 decimals |
| Inputs | daily total returns |
| Python | `build_analytics` → `correlation_matrix.csv`, `correlation_long.csv`; rolling correlation in notebook 03 |
| SQL | `CORR()` with SPY in query Q14 |
| Excel | not computed |
| Power BI | `Correlation Value` (matrix on the Sector page), `Avg Pairwise Correlation` |
| Validation and caveats | Power BI 8 pairs checked. Correlation rises in crashes (0.13 in 2017 vs 0.76 in the COVID crash), so full-period values overstate diversification in a sell-off. |

## 20. Sector return

| Field | Value |
|---|---|
| Definition | The return of an equal-weight basket of a sector's two stocks. |
| Business question | Which sectors led and lagged, and when did leadership change? |
| Formula | sector daily return = mean of member stocks' daily returns; then compounded as in KPI 3 |
| Unit and display | % |
| Inputs | daily returns, `stocks.sector` |
| Python | `build_analytics` → `sector_returns_daily.csv`, `sector_metrics.csv`, `sector_quarterly_returns.csv` |
| SQL | `v_sector_daily_returns`; queries Q03, Q08 (`RANK() OVER`) |
| Excel | `Sector Analysis` (`AVERAGEIFS` of stock KPIs) and `Sector Pivot` |
| Power BI | the `Stock …` measures with `Sectors[sector]` on the axis |
| Validation and caveats | 27,643 sector-days match SQL. Power BI 176 sector values match. Two stocks per sector are illustrative baskets, not official sector indices. Excel's `Sector Analysis` averages the two stocks' KPIs, which is a different (simpler) definition and is labelled "Avg". |

## 21. Portfolio value

| Field | Value |
|---|---|
| Definition | Market value of the shares held plus cash in the hypothetical portfolio. |
| Business question | What would $100,000 invested on 4 Jan 2016 be worth on a given day? |
| Formula | Σ shares × close + cash |
| Unit and display | US dollars, no decimals |
| Inputs | `portfolio_holdings_daily`, `portfolio_values_daily` |
| Python | `portfolio.run_portfolio` (whole shares, trades at the close, $0 commission, dividends to cash on the ex-date, quarterly or buy-and-hold) |
| SQL | table `portfolio_values`; `v_portfolio_returns_sql` recomputes daily returns |
| Excel | `Portfolio Analysis!B6` (end value) and the daily value columns |
| Power BI | `Portfolio Value`, `Portfolio Start Value`, `Benchmark Value Same Start` |
| Validation and caveats | Daily returns match SQL on 5,028 rows. Cross-checked against an equal-weight Adj Close model: gap −5.2 points (quarterly, cash drag) and −37 points (buy-and-hold, about $40.5k of dividends left in cash). Hypothetical: hindsight-selected stocks, no taxes or spreads. |

## 22. Profit contribution

| Field | Value |
|---|---|
| Definition | Dollars each stock added to the portfolio while held. |
| Business question | Which holdings drove the result? |
| Formula | Σ_t shares_{t−1} × (Close_t − Close_{t−1} + Dividend_t) |
| Unit and display | US dollars; share of total profit in % |
| Inputs | holdings, close, dividends |
| Python | `portfolio.contributions` → `portfolio_contribution_by_stock.csv`, `_by_sector.csv` |
| SQL | not computed |
| Excel | `Portfolio Analysis` contribution block (with a check that the sum equals the dollar gain) |
| Power BI | `Profit Contribution` |
| Validation and caveats | Sums exactly to the portfolio's gain (tested in `tests/test_pipeline_outputs.py`). Power BI 22 values match. |

## 23. Allocation weight

| Field | Value |
|---|---|
| Definition | Share of total portfolio value held in a stock or sector on a date. |
| Business question | How concentrated did the portfolio become, and how much did rebalancing change that? |
| Formula | market_value / total_value (total includes cash) |
| Unit and display | %, 1 decimal |
| Inputs | holdings, values |
| Python | `portfolio_final_allocation_*.csv` |
| SQL | `v_portfolio_latest_allocation`; query Q12 |
| Excel | `Portfolio Analysis` allocation table (`tblAlloc`) |
| Power BI | `Weight at End`, `Holdings Value at End` |
| Validation and caveats | Power BI 11 sector weights match. |

## 24. Dividends received

| Field | Value |
|---|---|
| Definition | Cash dividends paid into the portfolio. |
| Business question | How much of the return came as cash income? |
| Formula | Σ shares held on the ex-date × dividend per share |
| Unit and display | US dollars |
| Inputs | holdings, `prices_daily.dividends` |
| Python | `portfolio_values_daily.dividends_received` |
| SQL | dividend events per stock in query Q17 |
| Excel | `Portfolio Analysis` |
| Power BI | `Dividends Received` |
| Validation and caveats | Power BI 2 values match. Credited on the ex-date rather than the pay date (a few weeks earlier than in reality). |
