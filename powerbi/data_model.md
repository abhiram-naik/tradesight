# Power BI data model

`TradeSight.pbix` imports the CSV outputs of the Python pipeline. It recalculates nothing in Power Query except type conversion and row filters: every number starts either from a daily return or from a value that Python and PostgreSQL already reconciled.

## Tables

| Table | Rows | Source file | Grain | Notes |
|---|---:|---|---|---|
| `Calendar` | 2,514 | data/processed/calendar.csv | one NYSE trading session | Date dimension built from SPY's sessions. `Month Name` sorts by `month`. |
| `Stocks` | 22 | data/processed/stocks.csv | one stock | Benchmarks are filtered out so the Symbol slicer lists stocks only. |
| `Sectors` | 11 | the sector names in stocks.csv | one GICS sector | Written as a literal table by the generator (see below). |
| `Benchmarks` | 2 | literal | SPY, ^GSPC | Disconnected slicer table; SPY sorts first and is the default. |
| `Portfolios` | 2 | literal | quarterly, buy_and_hold | Disconnected slicer table; quarterly is the default. |
| `Returns` | 55,286 | data/processed/returns_daily.csv | stock × day | Daily total return from Adj Close. Stocks only. |
| `Technicals` | 55,308 | data/processed/daily_technicals.csv | stock × day | Adj close, SMAs, rolling volatility, volume z-score, drawdown. Stocks only. |
| `BenchmarkDaily` | 5,028 | data/processed/daily_technicals.csv | benchmark × day | Same columns for SPY and ^GSPC. |
| `RiskFree` | 2,514 | data/processed/risk_free_daily.csv | day | 3-month T-bill (FRED DTB3) as a daily rate, carried forward to every session. |
| `PortfolioValues` | 5,028 | data/processed/portfolio_values_daily.csv | portfolio × day | Value, cash, dividends, daily return. Two DAX calculated columns: `running_peak` and `drawdown`. |
| `Holdings` | 110,616 | data/processed/portfolio_holdings_daily.csv | portfolio × stock × day | Shares and market value. |
| `Contributions` | 110,572 | data/processed/portfolio_contributions_daily.csv | portfolio × stock × day | Profit in dollars: shares × (price change + dividend). |
| `StockMetrics` | 22 | reports/tables/stock_metrics.csv | stock | Full-period metrics from Python (used only for the static max drawdown column). |
| `Correlation` | 484 | reports/tables/correlation_long.csv | stock pair | Correlation of daily returns, 2016–2025. |
| `VolumeAnomalies` | 820 | reports/tables/volume_anomalies.csv | stock × day | Days with volume z-score ≥ 4 against the previous 60 days (loaded for drill-down; not on a page yet). |
| `_Measures` | 1 | DAX `DATATABLE` | n/a | Holds the 92 measures (see dax_measures.md). |

Row counts are after the Power Query filters (benchmarks removed from stock tables).

## Relationships

All relationships are many-to-one with a single filter direction, from the dimension to the fact table. There are no bidirectional or many-to-many relationships.

```
Sectors 1 ─── * Stocks 1 ─── * Returns, Technicals, Holdings, Contributions, StockMetrics, VolumeAnomalies, Correlation (symbol_a)
Calendar 1 ─── * Returns, Technicals, BenchmarkDaily, RiskFree, PortfolioValues, Holdings, Contributions, VolumeAnomalies
Benchmarks 1 ─── * BenchmarkDaily
Portfolios 1 ─── * PortfolioValues, Holdings, Contributions
```

## Design decisions

- **Star schema around `Calendar` and `Stocks`.** The date slicer filters `Calendar`, which filters every fact table, so every measure follows the selected window without time-intelligence functions.
- **Benchmarks are kept out of `Stocks`.** If SPY were a row in `Stocks`, an unfiltered stock basket would include the index. Benchmark prices live in their own table and are picked with a disconnected slicer.
- **Slicer-driven measures instead of relationships for the benchmark and portfolio choice.** `SELECTEDVALUE(…, "SPY")` keeps a sensible default when nothing or both are selected, and the slicers are set to single select.
- **No auto date/time tables.** The model sets `__PBI_TimeIntelligenceEnabled = 0`, so the date column has no hidden hierarchy tables.
- **Sectors as a literal table.** A Power Query `Table.Distinct` step on stocks.csv raised "a cyclic reference was encountered" in Power BI Desktop, so the generator reads the 11 sector names from the same CSV and writes them as a literal table.
- **CSV paths.** The queries point to `C:\Users\nenav\Downloads\TradeSight\…`. On another computer, run `python powerbi/build_pbip.py <out_dir> <your repo path>` to regenerate the project with your path (see dashboard_guide.md).
