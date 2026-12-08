# Power BI dashboard guide

`TradeSight.pbix` has five pages. Each page has a **Date range** slicer and a **Benchmark** slicer (SPY total return by default, or the ^GSPC price index). Pages about stocks add **Sector** and **Symbol** slicers, and the portfolio page adds a **Portfolio** slicer. Every KPI is a DAX measure that recalculates for the selected window (see `dax_measures.md`).

The `.pbix` holds ten years of daily prices, so it is not on GitHub (the data licence decision is in the README). The screenshots below are from the saved file, and the project can be rebuilt from the repo in about five minutes (see "Rebuild it" below).

## Page 1: Market Overview

![Market overview](screenshots/01_market_overview.png)

- **Cards:** benchmark total return, annualised return, volatility, Sharpe ratio, max drawdown and number of trading days in the window.
- **Growth of $1:** the benchmark against an equal-weight, buy-and-hold basket of the 22 stocks, both starting at 1 on the first day of the window.
- **Calendar-year returns:** benchmark against the equal-weight universe. Over 2016–2025 the universe beat SPY in 7 of 10 years (2016–2022) and trailed it in 2023–2025.
- **Drawdown:** how far the benchmark was below its running peak on each day. The COVID trough (−33.7%, 23 March 2020) and the 2022 bear market stand out.
- **Benchmark by year:** return, volatility, max drawdown and worst day per year.

## Page 2: Stock Performance

![Stock performance](screenshots/02_stock_performance.png)

- **Cards:** for the selected stocks (one stock, a sector, or all 22 as an equal-weight basket): total and annualised return, volatility, Sharpe, beta and return minus the benchmark.
- **Stock scorecard:** one row per stock, sorted by total return. The last column is coloured from red (behind the benchmark) to blue (ahead).
- **Total return by stock** and **growth of $1** of the selection against the benchmark.

## Page 3: Portfolio Analytics

![Portfolio analytics](screenshots/03_portfolio_analytics.png)

- **Cards:** value at the end of the window, total and annualised return, Sharpe, max drawdown, return minus benchmark, dividends received.
- **Portfolio vs benchmark:** the portfolio's dollar value against the benchmark started with the same dollars.
- **Profit contribution by stock:** dollars earned from price changes and dividends while held.
- **Allocation by sector** on the last day of the window, and a **year × quarter return heatmap**.

## Page 4: Risk Analytics

![Risk analytics](screenshots/04_risk_analytics.png)

- **Cards:** 1-day historical VaR and CVaR at 95%, volatility, max drawdown of the basket, worst day, beta.
- **Risk vs return scatter:** annualised volatility against annualised return per stock.
- **Risk table:** VaR, CVaR, volatility, beta and worst day for the window, plus the full-period max drawdown from Python.
- **Rolling 63-day volatility** and **drawdown from running peak** for the selected stocks (averaged when several are selected).

## Page 5: Sector Intelligence

![Sector intelligence](screenshots/05_sector_intelligence.png)

- **Annualised return and volatility by sector**: each sector is the equal-weight pair of its two stocks.
- **Sector scorecard:** Sharpe, beta, max drawdown, VaR.
- **Sector return by calendar year:** heatmap that shows leadership rotating (Energy worst in 2020, best in 2021 and 2022).
- **Correlation matrix** of daily returns (full period), white to blue.

## How to use it

1. Drag the ends of the **Date range** slider, or type dates into the two boxes. All cards, charts and tables update.
2. Pick a **Sector** to see that sector's two stocks, or a **Symbol** (Ctrl+click for several).
3. Switch the **Benchmark** to ^GSPC to see the effect of leaving dividends out: SPY returned +300% over 2016–2025 with dividends, ^GSPC +240% without.
4. On the portfolio page, switch **Portfolio** to buy-and-hold to compare it with quarterly rebalancing.
5. Pages with max drawdown can take a few seconds to update (see the known limits in `dax_measures.md`).

## Rebuild it

The report is generated from code, so it can be rebuilt on any Windows PC with Power BI Desktop:

1. Run the Python pipeline so `data/processed/` and `reports/tables/` exist (`python -m src.pipeline --no-db`; see the README).
2. Generate the Power BI project with your repo path:
   `python powerbi/build_pbip.py powerbi/pbip "C:\path\to\TradeSight"`
3. Power BI writes three files itself the first time it saves a project. Copy them from any project you have saved as PBIP in Power BI Desktop (File > Save as > Power BI project files): `definition/report.json`, `definition/version.json` and the theme file under `StaticResources/SharedResources/BaseThemes/`. Put them in the same places under `powerbi/pbip/TradeSight.Report/`.
4. In Power BI Desktop, press Ctrl+O and open `powerbi/pbip/TradeSight.pbip`. Click **Refresh now** in the yellow bar (about one minute).
5. File > Save as > Browse this device > type **Power BI file (*.pbix)** > `TradeSight.pbix`.

If a page shows "Something went wrong" right after opening, click **Refresh now** again: visuals can render before every table has loaded.

## Checks done on this file

- Every value visible in the five screenshots (539 values) was typed into `powerbi/dax_values_read_from_dashboard.csv` and recomputed in Python by `python -m src.analytics.reconcile_powerbi`. All 539 match to the last displayed digit. Results: `reports/tables/reconciliation_powerbi_vs_python.csv`.
- The CSVs were refreshed into the model on 8 December 2026 from the same pipeline run as the Excel workbook and the SQL database.
