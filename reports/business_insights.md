# Business insights: US equities, 2016–2025

**Scope.** 22 large US stocks (two from each of the 11 GICS sectors) and two benchmarks: SPY (S&P 500 ETF, total return) and ^GSPC (S&P 500 index, price only). Daily data from 4 January 2016 to 31 December 2025, 2,514 trading sessions, downloaded from Yahoo Finance on 8 December 2026. Returns include dividends unless stated.

**Read this first.** This is historical analysis for learning, not investment advice. The 22 stocks are large companies that exist today, so the sample has **survivorship bias**: firms that shrank or failed over the decade cannot be in it. The portfolio is **hypothetical** (no taxes, spreads or commissions). Every number below is reproduced by the pipeline and cross-checked in Python, SQL, Excel and Power BI (`reports/reconciliation.md`).

## Executive summary

1. **The S&P 500 (SPY) returned +300% in ten years (14.9% a year)**, with one crash of −33.7% in 2020 and two down years (2018 and 2022).
2. **An equal-weight portfolio of the 22 stocks, rebalanced quarterly, did better on both return and risk**: $100,000 became $461,583 (+361.6%, 16.6% a year) with lower volatility (16.7% vs 18.0%) and a higher Sharpe ratio (0.87 vs 0.74). Part of this edge comes from picking companies that survived (see the caveat above).
3. **Returns were concentrated.** Three stocks (AAPL, CAT, MSFT) returned over +900%, while Disney returned only +20%. Only 10 of the 22 stocks beat SPY on total return, and only 5 on risk-adjusted return.
4. **Diversification failed when it was needed most.** The average correlation between stocks rose from 0.13 in 2017 to 0.76 in the COVID crash, so the portfolio fell almost as far as the index (−33.5% vs −33.7%).
5. **Sector leadership rotated.** Information Technology led the decade (27.7% a year), but Energy was the worst sector in 2020 and the best in 2021 and 2022.
6. **Rebalancing changed where the profit came from**: it cut Technology's share of profit from 25% to 15.5% and added about $39,000 of final value compared with buy-and-hold.

## 1. Market performance

| Benchmark | Total return | Per year | Volatility | Sharpe | Max drawdown |
|---|---:|---:|---:|---:|---:|
| SPY (with dividends) | +300.3% | 14.92% | 18.0% | 0.744 | −33.7% |
| ^GSPC (price only) | +240.1% | 13.06% | 18.1% | 0.650 | −33.9% |

- **Dividends were worth about 1.9 percentage points a year** (14.92% vs 13.06%). $1 in SPY became about $4.00; in the price index, about $3.40. Any comparison of a stock's total return against ^GSPC would flatter the stock, so TradeSight benchmarks against SPY.
- **Eight of ten years were positive.** 2018 (−4.6%) came from a fourth-quarter sell-off and 2022 (−18.2%) from the inflation and interest-rate bear market.
- **A calendar-year return hides the path.** 2020 ended +18.3% even though SPY fell 33.7% between 19 February and 23 March. Its volatility that year (33.4%) was the highest of the decade. SPY regained its peak on 10 August 2020.
- **Returns are fat-tailed.** SPY had 34 days moving more than 3 standard deviations, against about 7 expected if returns were normally distributed. This is why the risk figures use historical VaR rather than a normal-distribution formula.

## 2. Stock performance

| Rank | Best total return | | Worst total return | |
|---|---|---:|---|---:|
| 1 | AAPL | +1,044.5% | DIS | +19.9% |
| 2 | CAT | +976.5% | KO | +125.8% |
| 3 | MSFT | +907.9% | AMT | +132.0% |

- **Ten stocks beat SPY's +300% total return**, but **only five (MSFT, AAPL, CAT, GOOGL, JPM) beat its Sharpe ratio of 0.744.** Single stocks carry company-specific risk (volatility 18–33%) that the index diversifies away.
- **MSFT had the best risk-adjusted return** (Sharpe 0.920), just ahead of AAPL (0.913).
- **More risk was partly rewarded.** Across the 22 stocks, the rank correlation between volatility and return was +0.53, and between beta and return +0.70: market sensitivity explained returns better than total volatility. The exceptions matter: DIS, XOM and CVX were as volatile as the winners but returned far less, while JNJ and PG earned moderate returns at index-like volatility.

## 3. The hypothetical portfolio

$100,000 on 4 January 2016, split equally across the 22 stocks, whole shares only, trades at the close, no commission, dividends kept as cash until the next rebalance.

| | Quarterly rebalance | Buy and hold | SPY |
|---|---:|---:|---:|
| Value on 31 Dec 2025 | $461,583 | $422,437 | $400,253 |
| Total return | +361.6% | +322.4% | +300.3% |
| Annualised return | 16.58% | 15.54% | 14.92% |
| Volatility | 16.7% | 16.2% | 18.0% |
| Sharpe ratio | 0.874 | 0.840 | 0.744 |
| Max drawdown | −33.5% | −30.6% | −33.7% |
| Beta vs SPY | 0.87 | 0.87 | 1.00 |
| 1-day VaR 95% | 1.48% ($6,817) | 1.48% ($6,233) | 1.69% |
| Dividends received | $55,635 | $40,541 | n/a |

- **Both portfolios beat SPY with less volatility.** Equal weighting gives the defensive sectors (Utilities, Staples, Health Care) the same weight as Technology, which is consistent with the lower beta of 0.87.
- **Quarterly rebalancing ended $39,000 higher than buy-and-hold** in this period. It sold winners and bought laggards, which helped when Energy and Financials rebounded in 2021. This is specific to this decade; in a market where the same leaders keep winning, rebalancing would cost return.
- **The crash hit almost as hard.** The quarterly portfolio peaked on 14 February 2020, bottomed on 23 March (−33.5%) and recovered on 5 August 2020, five days before SPY.
- **Cash drag is real.** Holding dividends in cash cost buy-and-hold about 37 percentage points of return compared with reinvesting them the same day (about $40,500 of dividends sat in cash, 6.6% of the portfolio on average). For the quarterly portfolio the cost was 5.2 points. Both numbers are in `reports/tables/portfolio_metrics.csv`.

**Where the profit came from (quarterly portfolio).** GOOGL ($32,531), CAT ($32,079) and AAPL ($30,618) contributed most; DIS ($5,176) least. By sector, Technology contributed 15.5% of profit, Financials 12.8%, Industrials 11.4%, and Energy 9.1% (3.2% under buy-and-hold).

## 4. Risk

- **Correlations rise in crashes.** The average pairwise correlation was 0.40 over the decade, 0.13 in calm 2017 and 0.76 during the COVID crash. Same-sector pairs move together most: BAC–JPM 0.88, CVX–XOM 0.83, GOOGL–MSFT 0.70. The least correlated pair was AMZN–DUK (0.08).
- **Volatility comes in regimes.** SPY's rolling volatility fell to about 5% in late 2017 and spiked to about 60% by May 2020, with smaller spikes in early 2018, late 2018, 2022 and April 2025. A single ten-year volatility number averages these together.
- **The riskiest stocks on a bad day** (1-day VaR 95%) were AMZN (3.12%), BAC (2.86%) and CAT (2.85%). The deepest drawdowns were UNH (−61.4%), XOM (−61.3%) and DIS (−60.7%).
- **Volume spikes with falling prices.** Trading volume peaked in March 2020 at 2.4 times a normal day. Days with the largest price moves traded well above normal volume (Spearman ρ ≈ 0.35 between move size and volume z-score).

## 5. Sectors

| Sector (2 stocks) | Return per year | Volatility | Sharpe | Max drawdown |
|---|---:|---:|---:|---:|
| Information Technology (AAPL, MSFT) | 27.7% | 25.6% | 1.00 | −32.0% |
| Industrials (CAT, HON) | 19.1% | 24.0% | 0.76 | −40.2% |
| Consumer Discretionary (AMZN, HD) | 18.8% | 24.2% | 0.75 | −40.8% |
| Financials (JPM, BAC) | 18.4% | 28.5% | 0.66 | −46.3% |
| Materials (APD, SHW) | 13.7% | 22.6% | 0.59 | −32.8% |
| Communication Services (GOOGL, DIS) | 13.6% | 24.1% | 0.56 | −47.0% |
| Health Care (JNJ, UNH) | 12.8% | 20.0% | 0.60 | −33.9% |
| Utilities (NEE, DUK) | 12.7% | 21.0% | 0.57 | −36.2% |
| Real Estate (PLD, AMT) | 12.7% | 23.8% | 0.53 | −39.4% |
| Energy (XOM, CVX) | 10.1% | 27.4% | 0.41 | −57.5% |
| Consumer Staples (PG, KO) | 9.2% | 16.6% | 0.49 | −30.2% |

- **The most volatile sectors were not the best rewarded.** Energy and Financials carried more risk than Industrials and Consumer Discretionary for less return.
- **Leadership rotated.** Energy fell 30.4% in 2020, then rose 52.1% in 2021 and 72.9% in 2022, the year most other sectors lost money. Technology led in 2019 (+73.5%) and 2023 (+54.5%) but fell 26.8% in 2022.
- **Two-stock sectors are illustrations, not sector indices.** Communication Services, for example, combines GOOGL (+730%) and DIS (+20%).

## Recommendations (for an investor or analyst using this kind of data)

1. **Judge holdings on risk-adjusted return, not total return.** Ten stocks beat the index on return; only five did once volatility is counted.
2. **Don't count on diversification in a crash.** Stress-test portfolios with crash-period correlations (about 0.76 here), not the long-run average (0.40).
3. **Use total-return benchmarks.** Leaving dividends out understates the market by about 1.9 points a year.
4. **Reinvest dividends or account for cash drag.** In buy-and-hold, uninvested dividends cost 37 percentage points over ten years.
5. **Look at rolling metrics alongside full-period ones.** Volatility and sector leadership changed sharply between regimes.

## Limitations

- Survivorship and selection bias: hand-picked, large, surviving companies.
- Two stocks per sector are illustrative baskets.
- Hypothetical portfolio: whole shares at the close, no costs or taxes, dividends credited on the ex-date.
- Yahoo Finance data is unofficial. It was checked for gaps, duplicates, price-rule violations and split handling (`reports/data_quality_report.md`) and found clean, but it is not audited exchange data.
- Ten years is one market regime with very low interest rates for most of it; results may not repeat.
