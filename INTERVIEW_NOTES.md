# Interview notes: TradeSight

Notes for explaining this project in an interview: what it does, the concepts behind it, and the questions you are likely to get.

## 1. The 30-second pitch

"TradeSight analyses ten years of daily data for 22 large US stocks and the S&P 500. I built the pipeline in Python with data-quality checks, loaded it into PostgreSQL, and calculated return and risk metrics: annualised return, volatility, Sharpe ratio, drawdown, beta and Value at Risk. I also simulated an equal-weight portfolio with real share counts and dividends. The results are in notebooks, an Excel workbook and a five-page Power BI dashboard. The main point is trust: every KPI is calculated independently in Python, SQL, Excel and DAX, and all of them agree. The key finding was that the equal-weight portfolio beat the index with less volatility, but its crash was almost as deep, because correlations between stocks jumped from 0.4 to about 0.76 in March 2020."

## 2. Finance concepts (plain words)

| Concept | Plain explanation | Formula used here |
|---|---|---|
| Adjusted close | Price adjusted backwards for splits and dividends, so its % change is the total return | Yahoo's Adj Close |
| Simple vs log return | Simple returns add up across stocks (portfolio = weighted average); log returns add up across time | r = P_t/P_{t−1} − 1; ln(1 + r) |
| Compounding | Returns multiply, they don't add: +50% then −50% is −25% | ∏(1 + r) − 1 |
| CAGR | The steady yearly rate giving the same end value | (1 + R)^(252/n) − 1 |
| Volatility | How much returns swing; annualised by √252 because variances of independent days add | σ_daily × √252 |
| Sharpe ratio | Extra return over cash per unit of risk | mean(r − rf) / σ(r − rf) × √252 |
| Max drawdown | Worst peak-to-trough fall | min(W / running max(W) − 1) |
| Beta | Sensitivity to the market: 1.2 = moves 1.2% per 1% market move | cov(r, m) / var(m) |
| Historical VaR 95% | Loss exceeded on only 5% of days, read from history | −5th percentile of r |
| CVaR | Average loss on those worst 5% of days | −mean(r ≤ 5th percentile) |
| Survivorship bias | Studying only companies that still exist today overstates past returns | stated as the main limitation |

**Why 252?** It's the number of trading days in a year. Using 365 would treat weekends as days with zero return and understate volatility.

**Why historical VaR and not the normal formula?** Returns are fat-tailed: SPY had 34 days beyond 3 standard deviations when a normal distribution predicts about 7. A normal VaR would understate the risk.

**Why SPY and not ^GSPC as the benchmark?** ^GSPC is a price index without dividends. Comparing a total-return stock with it flatters the stock by about 1.9 points a year.

## 3. Python

- **Pipeline design:** each step (`clean`, `analytics`, `load`, `queries`, `reconcile`) is a module with a `main()`; `src/pipeline.py` runs them in order. All settings live in one TOML file.
- **pandas techniques:** `pivot` to a date × symbol matrix, `pct_change`-style returns with `shift`, `groupby(...).apply` for per-symbol metrics, `rolling` windows (SMA, rolling volatility, z-scores against the *previous* 60 days with `shift(1)`), `merge_asof(direction="backward")` to attach the latest T-bill rate without look-ahead, `to_period("Q")` for calendar periods.
- **No look-ahead:** the volume z-score excludes today; the risk-free rate uses the last value published on or before the date; the portfolio trades at the same day's close using only prices up to that day.
- **Testing:** unit tests compare metrics with hand-calculated values; a synthetic fixture contains planted problems (missing day, duplicate row, OHLC violation, split, missing T-bill value) to prove the cleaning rules catch them; integration tests load a real PostgreSQL in CI.

## 4. SQL (PostgreSQL)

Window functions do most of the work. Examples from `sql/views.sql` and `sql/analytical_queries.sql`:

```sql
-- daily return
adj_close / LAG(adj_close) OVER (PARTITION BY symbol ORDER BY trade_date) - 1

-- 50-day moving average, blank until 50 rows exist
CASE WHEN COUNT(*) OVER w50 = 50 THEN AVG(adj_close) OVER w50 END
WINDOW w50 AS (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 49 PRECEDING AND CURRENT ROW)

-- compounding without a PRODUCT aggregate
EXP(SUM(LN(1 + ret_total))) - 1

-- running peak for max drawdown
MAX(w) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)

-- VaR with the same interpolation as numpy
-PERCENTILE_CONT(0.05) WITHIN GROUP (ORDER BY ret_total)

-- sector ranking per year
RANK() OVER (PARTITION BY year ORDER BY year_return DESC)
```

- **ROWS vs RANGE:** `ROWS BETWEEN 49 PRECEDING` counts rows (trading days); `RANGE` would count by value and treat ties together.
- **Schema:** composite primary keys (`symbol, trade_date`), foreign keys to the calendar and stocks, `CHECK` constraints (positive prices, BUY/SELL), an index on `trade_date` for date-range queries. Prices are `NUMERIC` (exact decimal), which is why SQL and Python differ by about 1e-10.

## 5. DAX and Power BI

- **Filter context:** the set of filters on a calculation (slicers, the row of a matrix, the bar on a chart). Every TradeSight KPI starts from `VALUES(Calendar[trade_date])`, the dates in the current filter context, so the same measure gives the full-period number on a card and the 2020 number on a "2020" matrix row.
- **Virtual tables and iterators:** `ADDCOLUMNS(VALUES(Calendar[trade_date]), "@r", [Stock Daily Return])` builds a table of daily returns; `PRODUCTX`, `STDEVX.S`, `PERCENTILEX.INC` and `AVERAGEX` aggregate it.
- **Context transition:** calling a measure inside `ADDCOLUMNS` turns the current row (one date) into a filter, so `[Stock Daily Return]` is evaluated for that date only.
- **Disconnected slicer tables:** Benchmark and Portfolio are chosen with `SELECTEDVALUE(Benchmarks[symbol], "SPY")` and applied inside `CALCULATE`, which gives a safe default when nothing is selected.
- **Running totals in DAX:** max drawdown needs a running peak; it is done with `FILTER(t, date <= d)` per date, which is O(n²), so it's used on cards and small tables only.
- **Star schema:** `Calendar` and `Stocks` dimensions filter the fact tables one way; no bidirectional relationships.
- **Built from code:** the report is generated as a PBIP project (TMDL model + PBIR visuals) by `powerbi/build_pbip.py`, then opened and saved as .pbix. It is reproducible and reviewable in Git.

## 6. Excel

`SUMIFS`, `AVERAGEIFS`, `COUNTIFS`, `MINIFS`/`MAXIFS` for per-stock KPIs from the long price table; `XLOOKUP` with an `INDEX/MATCH` fallback; array formulas for compounding (`PRODUCT(1 + range) − 1`) and Sharpe; `PERCENTILE.INC`, `STDEV.S`, `COVARIANCE.S`; a dropdown-driven stock explorer with a dynamic chart; a PivotTable; conditional formatting; and a reconciliation sheet that compares every Excel KPI with Python.

## 7. Questions you'll likely get

**"How do you know your numbers are right?"** Four independent implementations agree: Python vs SQL 21/21 checks (≤ 1e-7), Excel 246/246, Power BI 539/539 values. Plus unit tests with hand-calculated answers.

**"What was the hardest data problem?"** Corporate actions. Yahoo's Close is already split-adjusted, and spin-offs show up as fractional "splits" (e.g. Honeywell 1.061 in 2025). I proved the Close was adjusted by checking that prices didn't jump by the split ratio, and I rebuilt the total return from Close plus dividends to confirm Adj Close (differences only on a few ex-dividend days, max 0.1%).

**"Why didn't you remove outliers?"** The 155 extreme days were real events (COVID crash, the April 2025 tariff sell-off, earnings). Removing them would hide the risk the project measures. I flagged and explained them instead.

**"Why does your portfolio differ from an Adj Close model?"** Whole shares and dividends held in cash until the next rebalance. That cash drag is 5 points for quarterly rebalancing and 37 points for buy-and-hold over ten years. I report both numbers.

**"Is this a good strategy?"** I can't conclude that. The stocks were picked in 2026 from today's large companies (survivorship bias), the sample is 22 stocks over one decade, and there are no costs or taxes. It shows how equal weighting and rebalancing behaved in this period.

**"Sharpe ratio weaknesses?"** It treats upside and downside volatility the same, assumes returns are roughly normal, and depends on the period chosen. That's why I also show drawdown, VaR/CVaR and rolling volatility.

**"What would you add next?"** Transaction costs and taxes in the portfolio, a point-in-time universe (index members as of 2016) to remove survivorship bias, factor exposures (size, value, momentum), and an automated daily refresh.
