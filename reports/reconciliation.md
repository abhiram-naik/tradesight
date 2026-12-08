# Reconciliation: Python vs SQL vs Excel vs Power BI

The same KPIs are calculated four times, independently, from the same snapshot (Yahoo Finance, retrieved 8 Dec 2026):

| Tool | Starts from | How it calculates |
|---|---|---|
| **Python** (reference) | raw CSVs | `src/analytics/metrics.py`, `portfolio.py` |
| **PostgreSQL** | `daily_prices.adj_close` loaded into the database | window functions in `sql/views.sql` recompute returns, then every metric |
| **Excel** | the cleaned prices pasted into the workbook | worksheet formulas (`SUMIFS`, `STDEV.S`, `COVARIANCE.S`, `PERCENTILE.INC`, array `PRODUCT`), recalculated by Excel |
| **Power BI** | the processed daily return and value CSVs | DAX measures evaluated in the filter context of each visual |

## Summary

| Comparison | What is compared | Checks | Result | Tolerance |
|---|---|---:|---|---|
| Python vs SQL | daily returns (60,312), 10 risk metrics × 24 symbols, monthly returns (2,880), sector daily returns (27,643), volume z-scores, moving averages, rolling returns, portfolio daily returns (5,028) | 21 checks, about 490,000 values | **21/21 pass**; largest difference 5e-7 (moving averages, from NUMERIC price rounding), all others ≤ 7e-8 | 1e-7 + 1e-7 × \|value\| |
| Excel vs Python | 10 metrics × 22 stocks + benchmarks, portfolio KPIs | 246 | **246/246 PASS** in the copy recalculated and saved by Microsoft Excel | 1e-6 + 1e-6 × \|value\| |
| Power BI vs Python | every value visible on the 5 dashboard pages (cards, tables, matrices, bar labels), in its filter context: full period, single years, single quarters, sectors, both benchmarks, both portfolios | 539 | **539/539 match** to the last displayed digit | half of the last displayed digit |
| Unit and integration tests | metric functions, portfolio engine, cleaning rules on a fixture with planted errors, database load and queries, pipeline outputs, Excel cached values, Power BI generator and values | 56 | **56 passed** (`pytest`, 8 Dec 2026) | n/a |

Files: `reports/tables/reconciliation_python_vs_sql.csv`, `reports/reconciliation_python_sql.md`, the `Reconciliation` sheet of the workbook, `reports/tables/reconciliation_powerbi_vs_python.csv`.

## Headline KPIs side by side

Full period, 4 Jan 2016 to 31 Dec 2025. Python, SQL and Excel shown to 6 significant digits; Power BI as displayed on the dashboard.

| KPI | Python | SQL | Excel | Power BI |
|---|---:|---:|---:|---:|
| SPY total return | 3.00253 | 3.00253 | 3.00253 | 300.3% |
| SPY annualised return | 0.149215 | 0.149215 | 0.149215 | 14.92% |
| SPY annualised volatility | 0.180073 | 0.180073 | 0.180073 | 18.01% |
| SPY Sharpe ratio | 0.744246 | 0.744246 | 0.744246 | 0.744 |
| SPY max drawdown | −0.337173 | −0.337173 | −0.337173 | −33.7% |
| AAPL total return | 10.4452 | 10.4452 | 10.4452 | 1044.5% |
| AAPL beta vs SPY | 1.21745 | 1.21745 | 1.21745 | 1.217 |
| AAPL 1-day VaR 95% | 0.0276201 | 0.0276201 | 0.0276201 | 2.76% |
| MSFT Sharpe ratio | 0.920167 | 0.920167 | 0.920167 | 0.920 |
| DIS max drawdown | −0.607152 | −0.607152 | −0.607152 | −60.7% |
| Quarterly portfolio end value | $461,582.71 | $461,582.71 | $461,582.71 | $461,583 |
| Quarterly portfolio total return | 3.61583 | 3.61583 | 3.61583 | 361.6% |
| Information Technology annualised return | 0.276804 | (sector returns match day by day) | 0.268814 (average of the two stocks' CAGRs, a different definition) | 27.68% |

## What the differences are, and why

- **Floating point vs NUMERIC.** PostgreSQL stores prices as `NUMERIC(14,6)` and adjusted closes as `NUMERIC(18,10)`, so returns differ from Python's float64 at the 1e-10 level and moving averages at 5e-7. Within tolerance; no investigation needed.
- **Excel's sector table uses a simpler definition.** `Sector Analysis` averages the two stocks' KPIs (`AVERAGEIFS`), while Python, SQL and Power BI compound the average *daily* return of the two stocks. The sheet labels its columns "Avg …" and is not included in the 246 checks. Both definitions are documented in `kpi_dictionary.md`.
- **Power BI drawdown charts** measure from the running peak since January 2016, while the max drawdown *cards* measure inside the selected window. Both are labelled.
- **Portfolio vs Adj Close cross-check.** The share-level portfolio ends 5.2 points (quarterly) and 37.4 points (buy-and-hold) below an equal-weight model that reinvests dividends immediately. This is not an error: it is the cash drag of holding dividends in cash and buying whole shares. See `methodology.md` section 5.

## How to repeat the checks

```bash
python -m src.pipeline                      # clean, analytics, load PostgreSQL, queries, Python vs SQL
python -m src.analytics.reconcile_powerbi   # Power BI values (read from the screenshots) vs Python
pytest                                      # all tests; Excel and Power BI value checks run when the local files exist
```

The Excel check needs the workbook built (`python -m src.reporting.excel_report`) and then opened, recalculated and saved once in Excel, because openpyxl writes formulas without calculated values.
