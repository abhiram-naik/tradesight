-- TradeSight analytical views. These recompute metrics INDEPENDENTLY from the
-- raw price table (adj_close), so they can be reconciled against Python.
SET search_path TO tradesight;

-- 1. Daily total returns recomputed in SQL.
--    A return exists only if the symbol also has a price on the PREVIOUS trading
--    day (trading_day_index - 1). This prevents multi-day gaps being treated as one day.
CREATE OR REPLACE VIEW v_daily_returns_sql AS
SELECT p.symbol,
       p.trade_date,
       c.trading_day_index,
       p.adj_close,
       p.adj_close / LAG(p.adj_close) OVER w - 1                 AS ret_total,
       p.close / LAG(p.close) OVER w - 1                         AS ret_price,
       c.trading_day_index - LAG(c.trading_day_index) OVER w     AS day_gap
FROM daily_prices p
JOIN trading_calendar c USING (trade_date)
WINDOW w AS (PARTITION BY p.symbol ORDER BY p.trade_date);

CREATE OR REPLACE VIEW v_returns_clean AS
SELECT symbol, trade_date, trading_day_index, ret_total::double precision AS ret_total,
       ret_price::double precision AS ret_price
FROM v_daily_returns_sql
WHERE ret_total IS NOT NULL AND day_gap = 1;

-- 2. Prices with sector, moving averages (full windows only) and 252-day rolling return.
CREATE OR REPLACE VIEW v_prices_enriched AS
SELECT p.symbol, s.company_name, COALESCE(sec.sector_name, 'Benchmark') AS sector,
       p.trade_date, p.close, p.adj_close, p.volume,
       CASE WHEN COUNT(*) OVER w20  = 20  THEN AVG(p.adj_close) OVER w20  END AS sma_20,
       CASE WHEN COUNT(*) OVER w50  = 50  THEN AVG(p.adj_close) OVER w50  END AS sma_50,
       CASE WHEN COUNT(*) OVER w200 = 200 THEN AVG(p.adj_close) OVER w200 END AS sma_200,
       p.adj_close / LAG(p.adj_close, 252) OVER (PARTITION BY p.symbol ORDER BY p.trade_date) - 1 AS rolling_252d_return
FROM daily_prices p
JOIN stocks s USING (symbol)
LEFT JOIN sectors sec ON sec.sector_id = s.sector_id
WINDOW w20  AS (PARTITION BY p.symbol ORDER BY p.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW),
       w50  AS (PARTITION BY p.symbol ORDER BY p.trade_date ROWS BETWEEN 49 PRECEDING AND CURRENT ROW),
       w200 AS (PARTITION BY p.symbol ORDER BY p.trade_date ROWS BETWEEN 199 PRECEDING AND CURRENT ROW);

-- 3. Monthly returns: compound the daily returns inside each calendar month.
--    prod(1+r) is computed as EXP(SUM(LN(1+r))) because SQL has no PRODUCT aggregate.
CREATE OR REPLACE VIEW v_monthly_returns AS
SELECT r.symbol, c.year_month,
       EXP(SUM(LN(1 + r.ret_total))) - 1 AS monthly_return,
       COUNT(*)                          AS trading_days
FROM v_returns_clean r
JOIN trading_calendar c USING (trade_date)
GROUP BY r.symbol, c.year_month;

-- 4. Sector daily return = equal-weighted average of member stocks' returns.
CREATE OR REPLACE VIEW v_sector_daily_returns AS
SELECT sec.sector_name AS sector, r.trade_date, AVG(r.ret_total) AS ret_total, COUNT(*) AS n_stocks
FROM v_returns_clean r
JOIN stocks s USING (symbol)
JOIN sectors sec ON sec.sector_id = s.sector_id
GROUP BY sec.sector_name, r.trade_date;

-- 5. Full-period risk/return metrics per symbol, entirely in SQL.
--    annualised return = growth^(252/N) - 1 ; volatility = stddev_samp * sqrt(252)
--    Sharpe = avg(excess)/stddev_samp(excess) * sqrt(252); beta = covar_samp/var_samp vs SPY
--    VaR95 = -PERCENTILE_CONT(0.05) (linear interpolation, same as numpy default)
CREATE OR REPLACE VIEW v_stock_risk_metrics AS
WITH spy AS (
    SELECT trade_date, ret_total AS spy_ret FROM v_returns_clean
    WHERE symbol = (SELECT symbol FROM benchmarks WHERE is_primary)
),
base AS (
    SELECT r.symbol, r.trade_date, r.ret_total, r.ret_total - rf.rf_daily AS excess, spy.spy_ret
    FROM v_returns_clean r
    JOIN risk_free_rates rf USING (trade_date)
    LEFT JOIN spy USING (trade_date)
),
agg AS (
    SELECT symbol,
           COUNT(*)                                        AS trading_days,
           EXP(SUM(LN(1 + ret_total))) - 1                 AS total_return,
           AVG(ret_total)                                  AS avg_daily_return,
           STDDEV_SAMP(ret_total)                          AS daily_volatility,
           AVG(excess) / NULLIF(STDDEV_SAMP(excess), 0) * SQRT(252) AS sharpe_ratio,
           COVAR_SAMP(ret_total, spy_ret) / NULLIF(VAR_SAMP(spy_ret), 0) AS beta_vs_spy,
           -PERCENTILE_CONT(0.05) WITHIN GROUP (ORDER BY ret_total)     AS var_95_1d
    FROM base GROUP BY symbol
),
wealth AS (   -- wealth index per symbol: EXP(running SUM(LN(1+r)))
    SELECT symbol, trade_date,
           EXP(SUM(LN(1 + ret_total)) OVER (PARTITION BY symbol ORDER BY trade_date)) AS w
    FROM v_returns_clean
),
dd2 AS (       -- running peak includes the starting value 1.0 via GREATEST
    SELECT symbol, MIN(w / GREATEST(1.0, run_max) - 1) AS max_drawdown
    FROM (SELECT symbol, w, MAX(w) OVER (PARTITION BY symbol ORDER BY trade_date
                                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS run_max
          FROM wealth) x
    GROUP BY symbol
)
SELECT a.symbol, a.trading_days, a.total_return,
       POWER(1 + a.total_return, 252.0 / a.trading_days) - 1 AS annualized_return,
       a.avg_daily_return, a.daily_volatility,
       a.daily_volatility * SQRT(252)                          AS annualized_volatility,
       a.sharpe_ratio, d.max_drawdown, a.beta_vs_spy, a.var_95_1d
FROM agg a JOIN dd2 d USING (symbol);

-- 6. Volume anomalies: z-score vs the PREVIOUS 60 sessions (current day excluded -> no look-ahead).
CREATE OR REPLACE VIEW v_volume_zscores AS
SELECT symbol, trade_date, volume, ret_total, avg_prev_60, sd_prev_60,
       CASE WHEN n_prev = 60 AND sd_prev_60 > 0 THEN (volume - avg_prev_60) / sd_prev_60 END AS volume_z_60d
FROM (
    SELECT p.symbol, p.trade_date, p.volume, r.ret_total,
           AVG(p.volume)        OVER w AS avg_prev_60,
           STDDEV_SAMP(p.volume) OVER w AS sd_prev_60,
           COUNT(p.volume)      OVER w AS n_prev
    FROM daily_prices p
    LEFT JOIN v_returns_clean r USING (symbol, trade_date)
    WINDOW w AS (PARTITION BY p.symbol ORDER BY p.trade_date ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING)
) z;

-- 7. Latest portfolio allocation by stock and sector.
CREATE OR REPLACE VIEW v_portfolio_latest_allocation AS
SELECT h.portfolio_id, h.trade_date, h.symbol, sec.sector_name AS sector, h.shares, h.market_value, h.weight
FROM portfolio_holdings h
JOIN stocks s USING (symbol)
JOIN sectors sec ON sec.sector_id = s.sector_id
WHERE h.trade_date = (SELECT MAX(trade_date) FROM portfolio_holdings);

-- 8. Portfolio daily return recomputed from values (to reconcile with stored daily_return).
CREATE OR REPLACE VIEW v_portfolio_returns_sql AS
SELECT portfolio_id, trade_date, total_value,
       total_value / LAG(total_value) OVER (PARTITION BY portfolio_id ORDER BY trade_date) - 1 AS daily_return_sql
FROM portfolio_values;
