# Excel workbook guide

`TradeSight_Excel_Report.xlsx` recalculates the main KPIs with worksheet formulas, starting from the cleaned daily prices, so every number can be traced to a cell. It is built by `python -m src.reporting.excel_report` and then opened, recalculated and saved once in Excel (openpyxl writes formulas but not their results). The workbook holds Yahoo prices, so it is not on GitHub; the screenshots below show it.

Built and checked in Microsoft Excel 2021 (Office Home & Student). That version has no `XLOOKUP`, so every lookup is written as `IFERROR(XLOOKUP(…), INDEX(…, MATCH(…, 0)))`: Excel 365 uses XLOOKUP and Excel 2021 falls back to INDEX/MATCH with the same result.

## Sheets

| Sheet | What it shows | Excel features |
|---|---|---|
| **KPI Summary** | 15 headline KPIs (SPY return, best and worst stock, stocks beating SPY, highest Sharpe, portfolio value, reconciliation status) with the formula used for each | `XLOOKUP`/`INDEX-MATCH`, `COUNTIFS`, `SUMIFS`, `AVERAGEIFS`, `MAX`/`MIN`, FAIL highlight |
| Raw Market Data | The unmodified download (table `tblRaw`) | Excel Table |
| Cleaned Market Data | Typed prices with an Excel-calculated daily return and dollar volume per row | Autofilter, formulas per row |
| **Stock Performance** | Per symbol: first/last date, first/last Adj Close, total and annualised return, average return, volume, dollar volume, rank; plus a **stock explorer** (pick a symbol from the dropdown: monthly prices, returns and a chart update) | `MINIFS`/`MAXIFS`, `SUMIFS`, `AVERAGEIFS`, `COUNTIFS`, data validation dropdown, dynamic chart |
| Monthly Returns | Heatmap of monthly returns, with yearly totals | array `PRODUCT(1 + range) − 1`, 3-colour scale |
| Month-End Prices / Monthly Returns Long | Helper tables for the explorer and the PivotTable (`tblMonthly`) | |
| Sector Analysis | Average KPIs of each sector's two stocks, rank, chart | `AVERAGEIFS`, `MINIFS`, `SUMIFS`, `RANK.EQ` |
| **Sector Pivot** | PivotTable: average monthly return by sector (rows) and year (columns) | PivotTable from `tblMonthly` |
| Portfolio Analysis | Hypothetical portfolio vs SPY: values, returns, volatility, beta, allocation table (`tblAlloc`), profit contribution with a check that it adds up to the gain | `STDEV.S`, `COVARIANCE.S`/`VAR.S`, charts |
| **Risk Metrics** | Per symbol: volatility, Sharpe, max drawdown, beta, VaR 95%, compounded return; risk-return scatter | `STDEV.S`, array Sharpe, `COVARIANCE.S`, `PERCENTILE.INC`, colour scale |
| Daily Returns / Drawdown Helper | Daily return matrix and the wealth / running peak / drawdown columns behind max drawdown | `MAX` running peak |
| **Reconciliation** | 246 checks: each Excel KPI next to the Python value, absolute difference and PASS/FAIL | `ABS`, `IF`, tolerance 1e-6 + 1e-6 × \|Python\| |

## Screenshots

KPI summary: ![KPI summary](screenshots/01_kpi_summary.png)

Stock performance and explorer: ![Stock performance](screenshots/02_stock_performance.png)

Risk metrics: ![Risk metrics](screenshots/03_risk_metrics.png)

Reconciliation (246/246 PASS): ![Reconciliation](screenshots/04_reconciliation.png)

Sector PivotTable: ![Sector pivot](screenshots/05_sector_pivot.png)

## Formula notes

- **Total return** two ways: last ÷ first Adj Close − 1 (`Stock Performance!H`) and the compounded daily returns `PRODUCT(1 + r) − 1` (`Risk Metrics!H`). They agree to 1e-9, which confirms the daily returns are complete.
- **Sharpe** is an array formula: `AVERAGE(r − rf) / STDEV.S(r − rf) * SQRT(252)`, with the daily T-bill rate in its own column.
- **Max drawdown** uses the `Drawdown Helper` sheet: wealth = previous wealth × (1 + r), peak = `MAX(previous peak, wealth)` starting at 1, drawdown = wealth / peak − 1; `Risk Metrics!E` takes the `MIN`.
- **VaR 95%** = `−PERCENTILE.INC(returns, 0.05)`. `PERCENTILE.INC` interpolates linearly, exactly like numpy and PostgreSQL's `PERCENTILE_CONT`.
- Newer functions are saved with the `_xlfn.` prefix so they don't show `#NAME?` when the file is opened.

## Rebuild

```bash
python -m src.pipeline --no-db
python -m src.reporting.excel_report      # writes excel/TradeSight_Excel_Report.xlsx
```

Open the file in Excel, press **Ctrl+Alt+F9** (full recalculation), and save. Then `pytest tests/test_excel_reconciliation.py` reads the values Excel calculated and checks them against Python. The **Sector Pivot** sheet was added by hand in Excel (Insert > PivotTable from `tblMonthly`: Sector in Rows, Year in Columns, average of Monthly Return in Values, percentage format), because openpyxl cannot create PivotTables.
