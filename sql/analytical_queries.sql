-- =====================================================================
-- TradeSight analytical SQL (PostgreSQL). Run after sql/schema.sql,
-- loading and sql/views.sql:  psql "$DATABASE_URL" -f sql/analytical_queries.sql
-- Each query: PURPOSE / LOGIC / EXPECTED OUTPUT. Queries are separated by a
-- line '-- @query <id> <name>' so tests can run and check each one.
-- All returns are total returns from Adj Close unless stated.
-- =====================================================================
SET search_path TO tradesight;

-- @query Q01 top_10_performing_stocks
-- PURPOSE  Rank stocks by total return over the full period (2016-01-04..2025-12-31).
-- LOGIC    Compound daily returns with EXP(SUM(LN(1+r))); RANK() over the result.
-- EXPECTED 10 rows: symbol, sector, total_return (e.g. 10.4 = +1,040 %), return_rank 1..10.
WITH tr AS (
    SELECT r.symbol, EXP(SUM(LN(1 + r.ret_total))) - 1 AS total_return
    FROM v_returns_clean r JOIN stocks s USING (symbol)
    WHERE s.asset_type = 'stock'
    GROUP BY r.symbol
)
SELECT tr.symbol, sec.sector_name AS sector, ROUND(tr.total_return::numeric, 4) AS total_return,
       RANK() OVER (ORDER BY tr.total_return DESC) AS return_rank
FROM tr JOIN stocks s USING (symbol) JOIN sectors sec ON sec.sector_id = s.sector_id
ORDER BY return_rank
LIMIT 10;

-- @query Q02 monthly_stock_returns
-- PURPOSE  Monthly total return for every stock (input to heatmaps and the Excel monthly sheet).
-- LOGIC    View v_monthly_returns compounds the daily returns inside each calendar month.
-- EXPECTED 22 stocks x 120 months = 2,640 rows (+ benchmarks if not filtered).
SELECT m.symbol, m.year_month, ROUND(m.monthly_return::numeric, 6) AS monthly_return, m.trading_days
FROM v_monthly_returns m JOIN stocks s USING (symbol)
WHERE s.asset_type = 'stock'
ORDER BY m.symbol, m.year_month;

-- @query Q03 quarterly_sector_performance
-- PURPOSE  Which sector led each quarter?
-- LOGIC    Sector daily return = equal-weight mean of member returns (view);
--          compound by quarter; DENSE_RANK within each quarter.
-- EXPECTED 11 sectors x 40 quarters = 440 rows with rank_in_quarter 1..11.
WITH q AS (
    SELECT d.sector, c.year_quarter, EXP(SUM(LN(1 + d.ret_total))) - 1 AS quarter_return
    FROM v_sector_daily_returns d JOIN trading_calendar c USING (trade_date)
    GROUP BY d.sector, c.year_quarter
)
SELECT sector, year_quarter, ROUND(quarter_return::numeric, 6) AS quarter_return,
       DENSE_RANK() OVER (PARTITION BY year_quarter ORDER BY quarter_return DESC) AS rank_in_quarter
FROM q
ORDER BY year_quarter, rank_in_quarter;

-- @query Q04 average_daily_volume
-- PURPOSE  Liquidity per stock: average shares and average dollar volume traded per day.
-- LOGIC    AVG(volume), AVG(volume*close). Close (not Adj Close) is the price actually traded.
-- EXPECTED 22 rows ordered by dollar volume.
SELECT p.symbol, sec.sector_name AS sector,
       ROUND(AVG(p.volume))                       AS avg_daily_shares,
       ROUND(AVG(p.volume * p.close) / 1e6, 1)    AS avg_daily_dollar_volume_musd,
       RANK() OVER (ORDER BY AVG(p.volume * p.close) DESC) AS liquidity_rank
FROM daily_prices p JOIN stocks s USING (symbol) JOIN sectors sec ON sec.sector_id = s.sector_id
GROUP BY p.symbol, sec.sector_name
ORDER BY liquidity_rank;

-- @query Q05 highest_volatility_stocks
-- PURPOSE  Which stocks were the most volatile?
-- LOGIC    Annualised volatility = STDDEV_SAMP(daily return) * SQRT(252).
-- EXPECTED 22 rows, highest first; also each stock's worst single day.
SELECT r.symbol,
       ROUND((STDDEV_SAMP(r.ret_total) * SQRT(252))::numeric, 4) AS annualized_volatility,
       ROUND(MIN(r.ret_total)::numeric, 4)                         AS worst_day_return,
       RANK() OVER (ORDER BY STDDEV_SAMP(r.ret_total) DESC)        AS volatility_rank
FROM v_returns_clean r JOIN stocks s USING (symbol)
WHERE s.asset_type = 'stock'
GROUP BY r.symbol
ORDER BY volatility_rank;

-- @query Q06 moving_average_crossovers
-- PURPOSE  Find 'golden cross' (SMA50 crosses above SMA200) and 'death cross' events.
-- LOGIC    Compare today's SMA50-SMA200 sign with yesterday's using LAG(). Descriptive only.
-- EXPECTED A few events per stock with date and type.
WITH s AS (
    SELECT symbol, trade_date, sma_50, sma_200,
           SIGN(sma_50 - sma_200) AS state,
           LAG(SIGN(sma_50 - sma_200)) OVER (PARTITION BY symbol ORDER BY trade_date) AS prev_state
    FROM v_prices_enriched
    WHERE sma_200 IS NOT NULL
)
SELECT symbol, trade_date,
       CASE WHEN state > 0 THEN 'golden_cross' ELSE 'death_cross' END AS event
FROM s
WHERE prev_state IS NOT NULL AND state <> prev_state AND state <> 0
ORDER BY symbol, trade_date;

-- @query Q07 rolling_one_year_returns
-- PURPOSE  Best and worst trailing 1-year (252 trading day) return per stock, and the latest value.
-- LOGIC    rolling_252d_return from the view uses LAG(adj_close, 252): only past data.
-- EXPECTED 24 rows (stocks + benchmarks).
SELECT symbol,
       ROUND(MIN(rolling_252d_return)::numeric, 4) AS worst_1y,
       ROUND(MAX(rolling_252d_return)::numeric, 4) AS best_1y,
       ROUND((ARRAY_AGG(rolling_252d_return ORDER BY trade_date DESC))[1]::numeric, 4) AS latest_1y
FROM v_prices_enriched
WHERE rolling_252d_return IS NOT NULL
GROUP BY symbol
ORDER BY latest_1y DESC;

-- @query Q08 sector_rankings_by_year
-- PURPOSE  Sector leadership year by year.
-- LOGIC    Compound sector daily returns per calendar year; RANK() PARTITION BY year.
-- EXPECTED 11 x 10 = 110 rows.
WITH y AS (
    SELECT d.sector, c.year, EXP(SUM(LN(1 + d.ret_total))) - 1 AS year_return
    FROM v_sector_daily_returns d JOIN trading_calendar c USING (trade_date)
    GROUP BY d.sector, c.year
)
SELECT year, sector, ROUND(year_return::numeric, 4) AS year_return,
       RANK() OVER (PARTITION BY year ORDER BY year_return DESC) AS rank_in_year
FROM y ORDER BY year, rank_in_year;

-- @query Q09 month_over_month_change
-- PURPOSE  Month-over-month change in each stock's monthly return.
-- LOGIC    LAG() over months; change is in percentage points (return - previous return).
-- EXPECTED 22 x 120 rows; first month per stock has NULL change.
SELECT m.symbol, m.year_month, ROUND(m.monthly_return::numeric, 6) AS monthly_return,
       ROUND((LAG(m.monthly_return) OVER w)::numeric, 6) AS prev_month_return,
       ROUND((m.monthly_return - LAG(m.monthly_return) OVER w)::numeric, 6) AS mom_change_pp,
       ROUND((LEAD(m.monthly_return) OVER w)::numeric, 6) AS next_month_return
FROM v_monthly_returns m JOIN stocks s USING (symbol)
WHERE s.asset_type = 'stock'
WINDOW w AS (PARTITION BY m.symbol ORDER BY m.year_month)
ORDER BY m.symbol, m.year_month;

-- @query Q10 benchmark_comparison
-- PURPOSE  Each stock vs SPY: total return, excess return, and in how many calendar years it beat SPY.
-- LOGIC    Yearly compounded returns, joined to SPY's yearly return; subquery picks the primary benchmark.
-- EXPECTED 22 rows.
WITH y AS (
    SELECT r.symbol, c.year, EXP(SUM(LN(1 + r.ret_total))) - 1 AS yr
    FROM v_returns_clean r JOIN trading_calendar c USING (trade_date)
    GROUP BY r.symbol, c.year
), b AS (
    SELECT year, yr AS bench_yr FROM y WHERE symbol = (SELECT symbol FROM benchmarks WHERE is_primary)
), tot AS (
    SELECT symbol, EXP(SUM(LN(1 + ret_total))) - 1 AS total_return FROM v_returns_clean GROUP BY symbol
)
SELECT y.symbol,
       ROUND(MAX(t.total_return)::numeric, 4) AS total_return,
       ROUND((MAX(t.total_return) - (SELECT total_return FROM tot WHERE symbol = 'SPY'))::numeric, 4) AS excess_vs_spy,
       SUM(CASE WHEN y.yr > b.bench_yr THEN 1 ELSE 0 END) AS years_beat_spy,
       COUNT(*) AS years
FROM y JOIN b USING (year) JOIN tot t USING (symbol) JOIN stocks s USING (symbol)
WHERE s.asset_type = 'stock'
GROUP BY y.symbol
ORDER BY excess_vs_spy DESC;

-- @query Q11 volume_anomalies
-- PURPOSE  Days with abnormal trading volume and what the price did that day and the next.
-- LOGIC    z = (volume - mean of previous 60 days) / sd of previous 60 days (no look-ahead);
--          LEAD() gives the NEXT day's return (descriptive, never used as a signal).
-- EXPECTED Rows with z >= 4, largest first.
WITH z AS (
    SELECT v.*, LEAD(v.ret_total) OVER (PARTITION BY v.symbol ORDER BY v.trade_date) AS next_day_return
    FROM v_volume_zscores v
)
SELECT z.symbol, z.trade_date, z.volume, ROUND(z.volume_z_60d::numeric, 2) AS volume_z,
       ROUND(z.ret_total::numeric, 4) AS same_day_return, ROUND(z.next_day_return::numeric, 4) AS next_day_return
FROM z JOIN stocks s USING (symbol)
WHERE s.asset_type = 'stock' AND z.volume_z_60d >= 4
ORDER BY z.volume_z_60d DESC;

-- @query Q12 portfolio_allocation
-- PURPOSE  Latest allocation of each hypothetical portfolio by sector, vs the equal-weight target.
-- LOGIC    Sum the latest holdings' weights per sector; target = stocks in sector / total stocks.
-- EXPECTED 2 portfolios x 11 sectors.
SELECT a.portfolio_id, a.sector,
       ROUND(SUM(a.weight)::numeric, 4) AS weight,
       ROUND((COUNT(*)::numeric / (SELECT COUNT(*) FROM stocks WHERE asset_type = 'stock')), 4) AS target_weight,
       ROUND((SUM(a.weight) - COUNT(*)::numeric / (SELECT COUNT(*) FROM stocks WHERE asset_type = 'stock'))::numeric, 4) AS drift
FROM v_portfolio_latest_allocation a
GROUP BY a.portfolio_id, a.sector
ORDER BY a.portfolio_id, weight DESC;

-- @query Q13 risk_metrics_summary
-- PURPOSE  One table of risk metrics per symbol computed fully in SQL (reconciled with Python).
-- LOGIC    View v_stock_risk_metrics: Sharpe (excess over T-bill), max drawdown, beta, VaR95.
-- EXPECTED 24 rows.
SELECT symbol, ROUND(annualized_return::numeric, 4) AS ann_return, ROUND(annualized_volatility::numeric, 4) AS ann_vol,
       ROUND(sharpe_ratio::numeric, 3) AS sharpe, ROUND(max_drawdown::numeric, 4) AS max_drawdown,
       ROUND(beta_vs_spy::numeric, 3) AS beta, ROUND(var_95_1d::numeric, 4) AS var_95_1d
FROM v_stock_risk_metrics
ORDER BY sharpe DESC;

-- @query Q14 correlation_with_benchmark
-- PURPOSE  How closely each stock moved with the market.
-- LOGIC    CORR() of aligned daily returns with SPY (self-join on date).
-- EXPECTED 22 rows.
SELECT a.symbol, ROUND(CORR(a.ret_total, b.ret_total)::numeric, 3) AS corr_with_spy
FROM v_returns_clean a JOIN v_returns_clean b ON b.trade_date = a.trade_date AND b.symbol = 'SPY'
JOIN stocks s ON s.symbol = a.symbol
WHERE s.asset_type = 'stock'
GROUP BY a.symbol
ORDER BY corr_with_spy DESC;

-- @query Q15 portfolio_vs_benchmark_by_year
-- PURPOSE  Hypothetical portfolio yearly return vs SPY.
-- LOGIC    Compound portfolio daily returns and SPY daily returns per year.
-- EXPECTED 2 portfolios x 10 years.
WITH p AS (
    SELECT v.portfolio_id, c.year, EXP(SUM(LN(1 + v.daily_return))) - 1 AS port_return
    FROM portfolio_values v JOIN trading_calendar c USING (trade_date)
    WHERE v.daily_return IS NOT NULL
    GROUP BY v.portfolio_id, c.year
), b AS (
    SELECT c.year, EXP(SUM(LN(1 + r.ret_total))) - 1 AS spy_return
    FROM v_returns_clean r JOIN trading_calendar c USING (trade_date)
    WHERE r.symbol = 'SPY' GROUP BY c.year
)
SELECT p.portfolio_id, p.year, ROUND(p.port_return::numeric, 4) AS portfolio_return,
       ROUND(b.spy_return::numeric, 4) AS spy_return, ROUND((p.port_return - b.spy_return)::numeric, 4) AS excess
FROM p JOIN b USING (year)
ORDER BY p.portfolio_id, p.year;

-- @query Q16 trading_vs_calendar_days
-- PURPOSE  Show why annualisation uses trading days: sessions per year and long gaps.
-- LOGIC    COUNT sessions per year; MAX calendar-day gap between sessions.
-- EXPECTED 10 rows, about 250-252 sessions per year.
SELECT year, COUNT(*) AS trading_sessions, MAX(calendar_days_since_prev) AS longest_gap_days,
       SUM(CASE WHEN calendar_days_since_prev > 3 THEN 1 ELSE 0 END) AS sessions_after_holiday_gap
FROM trading_calendar GROUP BY year ORDER BY year;

-- @query Q17 dividend_income_by_stock
-- PURPOSE  Dividend events and cash per share by stock (corporate actions table).
-- LOGIC    Aggregate corporate_actions where action_type = 'dividend'.
-- EXPECTED Up to 24 rows (AMZN pays none; ^GSPC is an index).
SELECT symbol, COUNT(*) AS dividend_events, ROUND(SUM(value), 4) AS dividends_per_share_usd,
       MIN(action_date) AS first_ex_date, MAX(action_date) AS last_ex_date
FROM corporate_actions WHERE action_type = 'dividend'
GROUP BY symbol ORDER BY dividends_per_share_usd DESC;
