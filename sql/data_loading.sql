-- Manual alternative to `python -m src.database.load` using psql's client-side \copy.
-- Run from the repository root AFTER `python -m src.cleaning.clean` and
-- `python -m src.transformation.build_analytics`:
--     psql "$DATABASE_URL" -f sql/schema.sql
--     psql "$DATABASE_URL" -f sql/data_loading.sql
--     psql "$DATABASE_URL" -f sql/views.sql
-- The Python loader does the same thing and is what the tests use.
SET search_path TO tradesight;

-- Dimensions -------------------------------------------------------------
CREATE TEMP TABLE stg_stocks (symbol TEXT, company_name TEXT, sector TEXT, sub_industry TEXT,
                              headquarters TEXT, asset_type TEXT);
\copy stg_stocks FROM 'data/processed/stocks.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO sectors (sector_name)
SELECT DISTINCT sector FROM stg_stocks WHERE asset_type = 'stock' ORDER BY 1;

INSERT INTO stocks (symbol, company_name, sector_id, sub_industry, headquarters, asset_type)
SELECT s.symbol, s.company_name, sec.sector_id, s.sub_industry, s.headquarters, s.asset_type
FROM stg_stocks s LEFT JOIN sectors sec ON sec.sector_name = s.sector;

INSERT INTO benchmarks (symbol, description, return_kind, is_primary)
SELECT symbol, company_name, sub_industry, symbol = 'SPY' FROM stg_stocks WHERE asset_type = 'benchmark';

CREATE TEMP TABLE stg_cal (trade_date DATE, trading_day_index INT, year INT, quarter INT, month INT,
    year_month TEXT, year_quarter TEXT, weekday TEXT, iso_week INT, is_month_end BOOLEAN,
    is_month_start BOOLEAN, is_quarter_start BOOLEAN, calendar_days_since_prev NUMERIC);
\copy stg_cal FROM 'data/processed/calendar.csv' WITH (FORMAT csv, HEADER true)
INSERT INTO trading_calendar SELECT trade_date, trading_day_index, year, quarter, month, year_month, year_quarter,
    weekday, iso_week, is_month_end, is_month_start, is_quarter_start, calendar_days_since_prev::int FROM stg_cal;

-- Facts -------------------------------------------------------------------
CREATE TEMP TABLE stg_prices (symbol TEXT, open NUMERIC, high NUMERIC, low NUMERIC, close NUMERIC,
    adj_close NUMERIC, volume NUMERIC, dividends NUMERIC, stock_splits NUMERIC, capital_gains NUMERIC,
    trade_date DATE, quality_flags TEXT, usable_for_returns BOOLEAN);
\copy stg_prices FROM 'data/processed/prices_daily.csv' WITH (FORMAT csv, HEADER true)
INSERT INTO daily_prices SELECT symbol, trade_date, open, high, low, close, adj_close, ROUND(volume)::bigint,
    COALESCE(quality_flags, '') FROM stg_prices;
INSERT INTO corporate_actions
    SELECT symbol, trade_date, 'dividend', dividends FROM stg_prices WHERE dividends > 0
    UNION ALL SELECT symbol, trade_date, 'split', stock_splits FROM stg_prices WHERE stock_splits > 0
    UNION ALL SELECT symbol, trade_date, 'capital_gain', capital_gains FROM stg_prices WHERE capital_gains > 0;

\copy risk_free_rates (trade_date, rate_pct, rate_carried_forward, rf_daily) FROM 'data/processed/risk_free_daily.csv' WITH (FORMAT csv, HEADER true)
\copy daily_returns (symbol, trade_date, ret_total, ret_price, log_ret_total) FROM 'data/processed/returns_daily.csv' WITH (FORMAT csv, HEADER true)

-- Hypothetical portfolios -------------------------------------------------
INSERT INTO portfolios VALUES
 ('quarterly', 'Equal-weight, rebalanced on the first trading day of each quarter (hypothetical)', 100000, 0, TRUE),
 ('buy_and_hold', 'Equal-weight on day one, never rebalanced (hypothetical)', 100000, 0, TRUE);
CREATE TEMP TABLE stg_tx (transaction_id INT, portfolio_id TEXT, trade_date DATE, symbol TEXT, side TEXT, shares NUMERIC,
    price NUMERIC, gross_amount NUMERIC, commission NUMERIC, cash_after NUMERIC);
\copy stg_tx FROM 'reports/tables/portfolio_transactions.csv' WITH (FORMAT csv, HEADER true)
INSERT INTO portfolio_transactions SELECT portfolio_id, transaction_id, trade_date, symbol, side, shares::int, price,
    gross_amount, commission, cash_after FROM stg_tx;
CREATE TEMP TABLE stg_h (portfolio_id TEXT, trade_date DATE, symbol TEXT, shares NUMERIC, close NUMERIC,
    market_value NUMERIC, weight DOUBLE PRECISION, price_is_stale BOOLEAN);
\copy stg_h FROM 'data/processed/portfolio_holdings_daily.csv' WITH (FORMAT csv, HEADER true)
INSERT INTO portfolio_holdings SELECT portfolio_id, trade_date, symbol, shares::int, close, market_value, weight FROM stg_h;
CREATE TEMP TABLE stg_v (portfolio_id TEXT, trade_date DATE, holdings_value NUMERIC, cash NUMERIC, total_value NUMERIC,
    dividends_received NUMERIC, fees NUMERIC, is_rebalance BOOLEAN, stale_prices INT, daily_return DOUBLE PRECISION,
    cumulative_return DOUBLE PRECISION);
\copy stg_v FROM 'data/processed/portfolio_values_daily.csv' WITH (FORMAT csv, HEADER true)
INSERT INTO portfolio_values SELECT portfolio_id, trade_date, holdings_value, cash, total_value, dividends_received,
    fees, is_rebalance, daily_return FROM stg_v;
