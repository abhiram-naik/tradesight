# Methodology

How TradeSight goes from raw prices to the numbers in the reports. Every metric formula is in `reports/kpi_dictionary.md`; this document covers the sources, data handling, the portfolio model, validation, and the decisions behind them.

## 1. Question and scope

How did 22 large US stocks, their sectors and a simple equal-weight portfolio perform against the S&P 500 from 2016 to 2025, and how much risk did they carry?

- **Universe:** two stocks from each of the 11 GICS sectors, chosen among long-listed, large, liquid S&P 500 members: AAPL, MSFT (IT); GOOGL, DIS (Communication Services); AMZN, HD (Consumer Discretionary); PG, KO (Consumer Staples); JNJ, UNH (Health Care); JPM, BAC (Financials); CAT, HON (Industrials); XOM, CVX (Energy); NEE, DUK (Utilities); PLD, AMT (Real Estate); APD, SHW (Materials). The list is in `config/settings.toml`.
- **Benchmarks:** SPY (primary, total return through Adj Close) and ^GSPC (price index, no dividends).
- **Period:** 4 January 2016 to 31 December 2025: 2,514 NYSE sessions, 2,513 daily returns.

## 2. Sources

| Data | Source | Licence / terms | How it was fetched |
|---|---|---|---|
| Daily OHLC, close, adjusted close, volume, dividends, splits | Yahoo Finance via `yfinance` 1.8.0, `Ticker.history(auto_adjust=False, actions=True, repair=False)` | Yahoo terms: personal use. Raw and processed daily prices are therefore **not committed** to GitHub. | `src/data_collection/fetch_market_data.py`, run on 8 Dec 2026 04:49 UTC |
| 3-month Treasury bill rate | FRED series DTB3 | Public domain (US government) | same script |
| Company names and GICS sectors | `datasets/s-and-p-500-companies` on GitHub, commit `f2a0658` | CC BY-SA 4.0 (from Wikipedia) | pinned commit; copy in `data/external/` |

`data/raw/MANIFEST.json` records the retrieval time, library version and a SHA-256 hash of every raw file; all hashes were verified before cleaning. `repair=False` keeps Yahoo's data as delivered, so any problem shows up in the quality checks instead of being silently "fixed".

## 3. Cleaning and data quality

Run with `python -m src.cleaning.clean`; full results in `reports/data_quality_report.md` and `reports/tables/dq_*.csv`.

| Check | Result |
|---|---|
| Dates parse, numeric columns are numeric | all rows |
| Duplicate (symbol, date) rows | 0 |
| Missing values | 0 in every price and volume column |
| OHLC rules (low ≤ open/close ≤ high, prices > 0) | 0 violations |
| Trading days missing from a symbol (against SPY's calendar) | 0 |
| Zero-volume days | 1: ^GSPC on 2023-05-24 (an index-level reporting gap; the index has no traded volume of its own). Kept, volume not used for ^GSPC. |
| Splits: is Close already split-adjusted? | Yes. On all 10 split dates the close moved −2.5% to +3.4%, not by the split ratio. |
| Adj Close vs a rebuild from Close and dividends | Mean difference below 2e-6 per day for every symbol; the largest single-day gap is 0.1% (PLD, 13 March 2020). Gaps appear only on ex-dividend days with large price moves, because Yahoo uses the factor (1 − D / C_prev) rather than adding the dividend back. |
| Extreme daily moves (\|r\| ≥ 10% or ≥ 6σ vs the previous 60 days) | 155 flagged, all **kept** (see below) |
| Risk-free rate | DTB3 has 111 unpublished days; 18 trading days use the latest earlier rate (flagged `rate_carried_forward`) |

**Spin-offs recorded as fractional splits.** Yahoo lists ratios like 1.081 (APD, Oct 2016) and 1.00533, 1.011, 1.032, 1.061 (HON, 2016, 2018 and 2025). These dates match the companies' spin-offs (APD: Versum Materials; HON: AdvanSix, Garrett Motion, Resideo, and Solstice Advanced Materials, completed in October 2025). Because Close is already adjusted for them and returns come from Adj Close, no correction was needed. The portfolio engine needs no special handling either: it works in Yahoo's split-adjusted share units, so a split or spin-off ratio never changes its share counts. (The spun-off shares are not held separately. Because earlier closes are adjusted by the ratio, the portfolio's value does not drop on the spin-off date, as if the spun-off value had been reinvested in the parent.)

**Extreme moves were investigated, not removed.** 63 of the 155 flags fall in March 2020 (COVID crash and rebound), 10 in April 2025 (tariff announcement sell-off and the 9 April rebound, when SPY rose 10.5%), and 6 on 9–11 November 2020 (vaccine news, banks and energy +12% to +18%). The rest are company events visible in the data: earnings reactions (e.g. AMZN +13.2% on 27 Oct 2017, AMZN −14.0% on 29 Apr 2022) and UNH's −22.4% on 17 April 2025 after it cut guidance. None coincides with a split or a data gap, and no OHLC rule is broken, so they are real market moves. Removing them would hide exactly the risk the project measures.

**Cleaning rules.** Nothing is forward-filled before computing returns. A return needs two consecutive sessions of the same symbol (no such gaps exist, but the rule is enforced and tested with a fixture that has planted gaps). Rows that fail a rule would be kept and flagged in `quality_flags` / `usable_for_returns`, not deleted.

## 4. Metric conventions

- **Returns:** simple daily returns on Adj Close (total return). Compounded over periods. Log returns are stored only for the drawdown calculation in SQL and DAX (sum of logs = log of product).
- **Annualisation:** 252 trading days. Annualised return is geometric (CAGR).
- **Volatility:** sample standard deviation (n − 1) × √252.
- **Sharpe ratio:** on daily excess returns over the same day's T-bill rate, (1 + DTB3)^(1/252) − 1, joined backward as-of (no look-ahead).
- **Max drawdown:** the wealth index starts at 1.0 before the first return, so a loss on day one counts.
- **Beta:** covariance over variance on dates where both series have a return.
- **VaR / CVaR:** historical, 95%, one day, linear interpolation between order statistics.
- **Volume z-score:** today's volume against the mean and standard deviation of the *previous* 60 sessions.
- **Sector return:** equal-weight average of the two member stocks' daily returns (rebalanced daily), compounded.

## 5. Hypothetical portfolio

`src/analytics/portfolio.py`. Not a backtest of a trading strategy; it shows how an equal-weight holding of the universe would have behaved.

- $100,000 on 4 January 2016, equal dollar weight in the 22 stocks, **whole shares**, bought at the close, $0 commission.
- **Quarterly** variant: rebalance to equal weight at the close of the first session of each quarter. **Buy-and-hold** variant: never trade again.
- Cash dividends (shares held at the previous close × dividend) are credited on the **ex-date** and earn 0% until the next rebalance. Share counts are in Yahoo's split-adjusted units, so splits need no adjustment.
- If a price were missing, the position would be valued at its last close and not traded that day (flag `price_is_stale`; tested with the fixture).
- **Profit contribution** = shares held at the previous close × (price change + dividend). It adds up exactly to the portfolio's dollar gain.
- **Cross-check:** an independent equal-weight model built only from Adj Close (fractional shares, dividends reinvested immediately). Gap: −5.2 points (quarterly) and −37.4 points (buy-and-hold) over ten years. The gap is cash drag from dividends held in cash and whole-share rounding, and it is reported rather than hidden.

## 6. Tools and how they divide the work

| Tool | Role |
|---|---|
| Python (pandas, numpy) | Reference implementation: cleaning, metrics, portfolio, tables, figures |
| PostgreSQL 16 | Normalised schema with constraints and indexes, 9 views, 17 analytical queries; recomputes returns and risk metrics from prices with window functions |
| Jupyter notebooks 01–05 | Narrative analysis and 18 figures, executed end to end |
| Excel | Formula-driven workbook that recomputes KPIs from the cleaned prices (SUMIFS, AVERAGEIFS, XLOOKUP with an INDEX/MATCH fallback, array formulas, PivotTable, conditional formatting, a dropdown explorer) |
| Power BI | Five-page interactive dashboard; 92 DAX measures recompute every KPI for any date window, sector, stock, benchmark or portfolio |

## 7. Validation

| Check | Scope | Result |
|---|---|---|
| Unit tests | metric functions against hand-calculated values, portfolio engine on small cases, cleaning rules on a fixture with planted problems | `pytest` (count in `reports/reconciliation.md`) |
| Python vs SQL | returns, risk metrics, monthly and sector returns, volume z-scores, moving averages, portfolio returns | 21/21 checks within 1e-7 |
| Excel vs Python | 10 metrics × 22 stocks plus portfolio KPIs | 246/246 PASS after recalculation in Excel |
| Power BI vs Python | every value visible on the five dashboard pages | 539/539 equal to the last displayed digit |

Details: `reports/reconciliation.md`.

## 8. Limitations

- **Survivorship and selection bias.** The stocks were picked in 2026 from today's index; the result overstates what an investor choosing in 2016 could expect.
- **Two stocks per sector** are illustrations, not sector indices.
- **Unofficial data.** Yahoo Finance is not an audited source; it was checked but not compared with exchange records.
- **Portfolio realism.** No bid-ask spread, market impact, taxes, or dividend reinvestment between rebalances. Trades at the close assume the closing price is achievable.
- **One regime.** Ten years of mostly low interest rates and a strong US market.
- **Statistics, not forecasts.** Nothing here predicts future returns.
