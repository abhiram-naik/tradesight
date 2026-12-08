# TradeSight: Financial Market Intelligence & Investment Analytics

An end-to-end data analytics project on ten years of US stock market data (2016–2025): data collection and quality checks in **Python**, a normalised **PostgreSQL** database with window-function analytics, five **Jupyter** notebooks, a formula-driven **Excel** workbook and a five-page **Power BI** dashboard. Every KPI is calculated independently in all four tools and reconciled.

**Findings:** [reports/business_insights.md](reports/business_insights.md)

![Power BI: Portfolio analytics](powerbi/screenshots/03_portfolio_analytics.png)

## Key findings

- **The S&P 500 (SPY) returned +300% over 2016–2025** (14.9% a year), with a −33.7% crash in March 2020 and two losing years (2018, 2022).
- **An equal-weight portfolio of the 22 stocks, rebalanced quarterly, turned a hypothetical $100,000 into $461,583** (+361.6%), with lower volatility than SPY (16.7% vs 18.0%) and a higher Sharpe ratio (0.87 vs 0.74). The stock list was chosen with hindsight, so part of that edge is survivorship bias.
- **Only 5 of 22 stocks beat SPY on risk-adjusted return**, although 10 beat it on raw return. MSFT had the best Sharpe ratio (0.92); AAPL the highest return (+1,045%); DIS the lowest (+20%).
- **Diversification weakens in a crash:** the average correlation between stocks rose from 0.13 in 2017 to 0.76 in March 2020, so the portfolio fell almost as far as the index.
- **Sector leadership rotates:** Information Technology led the decade (27.7% a year), while Energy was the worst sector in 2020 and the best in 2021 and 2022.
- **Dividends matter:** SPY with dividends beat the price-only index by 1.9 points a year; holding dividends in cash cost the buy-and-hold portfolio 37 points over ten years.

This is historical analysis for learning, not investment advice.

## What's inside

| Part | Highlights | Where |
|---|---|---|
| Data collection | Yahoo Finance (yfinance), FRED T-bill rate, S&P 500 sector list at a pinned commit; SHA-256 manifest of every raw file | `src/data_collection/`, `data/raw/MANIFEST.json` |
| Cleaning and data quality | 12 checks (duplicates, gaps, OHLC rules, splits, spin-offs, Adj Close rebuild, extreme moves), problems flagged not deleted | `src/cleaning/`, [data quality report](reports/data_quality_report.md) |
| Metrics and portfolio | Returns, CAGR, volatility, Sharpe (on excess returns), max drawdown, beta, historical VaR/CVaR, rolling stats, volume z-scores; share-level portfolio with dividends, splits and rebalancing | `src/analytics/` |
| PostgreSQL | 13 tables with keys, checks and indexes; 9 views; 17 analytical queries using CTEs and window functions (`LAG`, `RANK`, running `MAX`, `PERCENTILE_CONT`, rolling `AVG … ROWS BETWEEN`) | `sql/`, results in `reports/sql_results/` |
| Notebooks | 01 data collection · 02 cleaning · 03 EDA · 04 financial metrics · 05 sectors; 18 figures | `notebooks/`, `reports/figures/` |
| Excel | 14 sheets: KPI summary, stock explorer with dropdown, monthly heatmap, PivotTable, risk metrics, 246-row reconciliation | [Excel guide](excel/EXCEL_GUIDE.md) |
| Power BI | 5 pages, slicers for date, sector, symbol, benchmark and portfolio, 92 DAX measures | [dashboard guide](powerbi/dashboard_guide.md), [DAX measures](powerbi/dax_measures.md), [data model](powerbi/data_model.md) |
| Reconciliation | Python vs SQL 21/21, Excel 246/246, Power BI 539/539 | [reconciliation](reports/reconciliation.md) |
| Tests | 56 tests incl. a synthetic fixture with planted data problems and a real PostgreSQL server in CI | `tests/`, `.github/workflows/ci.yml` |

## Dashboard

| Market overview | Stock performance |
|---|---|
| ![](powerbi/screenshots/01_market_overview.png) | ![](powerbi/screenshots/02_stock_performance.png) |
| **Risk analytics** | **Sector intelligence** |
| ![](powerbi/screenshots/04_risk_analytics.png) | ![](powerbi/screenshots/05_sector_intelligence.png) |

## Data

| Data | Source | Notes |
|---|---|---|
| 22 stocks (2 per GICS sector) + SPY + ^GSPC, daily OHLC, Adj Close, volume, dividends, splits | Yahoo Finance via yfinance 1.8.0, retrieved 8 Dec 2026 | 2,514 sessions, 4 Jan 2016 to 31 Dec 2025 |
| 3-month Treasury bill rate | FRED DTB3 | public domain |
| Company names and sectors | [datasets/s-and-p-500-companies](https://github.com/datasets/s-and-p-500-companies) at commit `f2a0658` | CC BY-SA 4.0 |

**What is and isn't in this repo.** Yahoo Finance data is for personal use, so the daily prices (`data/raw`, `data/processed`), the Excel workbook and the Power BI file are **not committed**. The repo contains all code, SQL, notebooks with their outputs, derived metric tables (`reports/tables/`), figures and screenshots. Running the pipeline downloads the same data again and rebuilds everything.

## How to run

Requires Python 3.12+ and, for the database steps, PostgreSQL 16.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m src.data_collection.fetch_market_data       # download raw data (about 1 minute)
cp .env.example .env                                   # set DATABASE_URL for your PostgreSQL
python -m src.pipeline                                 # clean, analytics, load DB, run queries, reconcile
#   or: python -m src.pipeline --no-db                 # without PostgreSQL

python -m src.reporting.excel_report                   # build the Excel workbook (then open, recalc, save in Excel)
python powerbi/build_pbip.py powerbi/pbip "C:\path\to\TradeSight"   # Power BI project (see dashboard guide)
python -m src.analytics.reconcile_powerbi              # Power BI values vs Python
jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb

pytest                                                 # 56 tests
```

A newer download can differ slightly from the published numbers because Yahoo revises adjusted prices when new dividends are paid. The numbers in this repo come from the snapshot recorded in `data/raw/MANIFEST.json`.

## Project structure

```
TradeSight/
├── config/settings.toml          universe, period, conventions, portfolio rules
├── data/                         raw / processed / external (prices git-ignored)
├── notebooks/                    01–05, executed
├── src/
│   ├── data_collection/          download + manifest
│   ├── cleaning/                 load, quality checks, cleaning
│   ├── transformation/           analytics tables
│   ├── analytics/                metrics, portfolio engine, reconciliations
│   ├── database/                 load into PostgreSQL, run queries
│   ├── reporting/                Excel builder
│   ├── visualization/            chart style
│   └── pipeline.py               runs every step in order
├── sql/                          schema, data loading (\copy), views, analytical queries
├── excel/                        guide + screenshots (workbook git-ignored)
├── powerbi/                      generator, DAX, model, guide, screenshots (.pbix git-ignored)
├── reports/                      insights, methodology, KPI & data dictionaries, reconciliation, tables, figures
└── tests/
```

## Documentation

- [Business insights](reports/business_insights.md): findings and recommendations
- [Methodology](reports/methodology.md): sources, cleaning, conventions, portfolio model, limitations
- [KPI dictionary](reports/kpi_dictionary.md): 24 KPIs, each traced through Python, SQL, Excel and Power BI
- [Data dictionary](reports/data_dictionary.md): every file, table and column
- [Reconciliation](reports/reconciliation.md): how the four tools agree
- [Interview notes](INTERVIEW_NOTES.md): the concepts behind the project, explained

## Limitations

Survivorship bias (stocks picked with hindsight), two stocks per sector, unofficial data source, a hypothetical portfolio without costs or taxes, and a single ten-year market regime. Details in the [methodology](reports/methodology.md#8-limitations).
