-- TradeSight PostgreSQL schema (PostgreSQL 14+)
-- Run: psql "$DATABASE_URL" -f sql/schema.sql
-- Design: one row per (symbol, trading day) for market data; dimension tables
-- for sectors/stocks/benchmarks/calendar; fact tables for the hypothetical portfolio.

DROP SCHEMA IF EXISTS tradesight CASCADE;
CREATE SCHEMA tradesight;
SET search_path TO tradesight;

CREATE TABLE sectors (
    sector_id   SERIAL PRIMARY KEY,
    sector_name TEXT NOT NULL UNIQUE           -- GICS sector, e.g. 'Information Technology'
);

CREATE TABLE stocks (
    symbol        TEXT PRIMARY KEY,
    company_name  TEXT NOT NULL,
    sector_id     INT REFERENCES sectors(sector_id),   -- NULL for benchmarks
    sub_industry  TEXT,
    headquarters  TEXT,
    asset_type    TEXT NOT NULL CHECK (asset_type IN ('stock', 'benchmark'))
);

CREATE TABLE benchmarks (
    symbol      TEXT PRIMARY KEY REFERENCES stocks(symbol),
    description TEXT NOT NULL,
    return_kind TEXT NOT NULL CHECK (return_kind IN ('total_return', 'price_return')),
    is_primary  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE trading_calendar (
    trade_date        DATE PRIMARY KEY,
    trading_day_index INT  NOT NULL UNIQUE,     -- 1..N, trading days (not calendar days)
    year              INT  NOT NULL,
    quarter           INT  NOT NULL,
    month             INT  NOT NULL,
    year_month        TEXT NOT NULL,
    year_quarter      TEXT NOT NULL,
    weekday           TEXT NOT NULL,
    iso_week          INT  NOT NULL,
    is_month_end      BOOLEAN NOT NULL,
    is_month_start    BOOLEAN NOT NULL,
    is_quarter_start  BOOLEAN NOT NULL,
    calendar_days_since_prev INT              -- 1 = next day, 3 = over a weekend, 4 = long weekend
);

-- Prices AND volume live together: they come from the same bar. Volume is in shares.
CREATE TABLE daily_prices (
    symbol        TEXT NOT NULL REFERENCES stocks(symbol),
    trade_date    DATE NOT NULL REFERENCES trading_calendar(trade_date),
    open          NUMERIC(14,6) NOT NULL,
    high          NUMERIC(14,6) NOT NULL,
    low           NUMERIC(14,6) NOT NULL,
    close         NUMERIC(14,6) NOT NULL,     -- split-adjusted, NOT dividend-adjusted
    adj_close     NUMERIC(18,10) NOT NULL,    -- split- and dividend-adjusted (total return basis)
    volume        BIGINT NOT NULL CHECK (volume >= 0),
    quality_flags TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (symbol, trade_date),
    CHECK (close > 0 AND adj_close > 0)
);
CREATE INDEX idx_daily_prices_date ON daily_prices (trade_date);

CREATE TABLE corporate_actions (
    symbol      TEXT NOT NULL REFERENCES stocks(symbol),
    action_date DATE NOT NULL,                 -- ex-date
    action_type TEXT NOT NULL CHECK (action_type IN ('dividend', 'split', 'capital_gain')),
    value       NUMERIC(18,8) NOT NULL,        -- USD per share (dividend) or ratio (split)
    PRIMARY KEY (symbol, action_date, action_type)
);

CREATE TABLE risk_free_rates (
    trade_date           DATE PRIMARY KEY REFERENCES trading_calendar(trade_date),
    rate_pct             NUMERIC(8,4) NOT NULL,     -- FRED DTB3, % per year
    rf_daily             DOUBLE PRECISION NOT NULL, -- (1 + rate)^(1/252) - 1
    rate_carried_forward BOOLEAN NOT NULL
);

-- Daily returns are stored (computed in Python) AND recomputed independently in
-- SQL views; tests compare the two.
CREATE TABLE daily_returns (
    symbol        TEXT NOT NULL REFERENCES stocks(symbol),
    trade_date    DATE NOT NULL REFERENCES trading_calendar(trade_date),
    ret_total     DOUBLE PRECISION NOT NULL,
    ret_price     DOUBLE PRECISION,
    log_ret_total DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);
CREATE INDEX idx_daily_returns_date ON daily_returns (trade_date);

CREATE TABLE portfolios (
    portfolio_id   TEXT PRIMARY KEY,               -- 'quarterly', 'buy_and_hold'
    description    TEXT NOT NULL,
    initial_cash   NUMERIC(14,2) NOT NULL,
    commission_usd NUMERIC(10,2) NOT NULL,
    is_hypothetical BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE portfolio_transactions (
    portfolio_id   TEXT NOT NULL REFERENCES portfolios(portfolio_id),
    transaction_id INT  NOT NULL,
    trade_date     DATE NOT NULL REFERENCES trading_calendar(trade_date),
    symbol         TEXT NOT NULL REFERENCES stocks(symbol),
    side           TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    shares         INT  NOT NULL CHECK (shares > 0),
    price          NUMERIC(14,6) NOT NULL,
    gross_amount   NUMERIC(16,4) NOT NULL,
    commission     NUMERIC(10,2) NOT NULL,
    cash_after     NUMERIC(16,4) NOT NULL,
    PRIMARY KEY (portfolio_id, transaction_id)
);

CREATE TABLE portfolio_holdings (
    portfolio_id TEXT NOT NULL REFERENCES portfolios(portfolio_id),
    trade_date   DATE NOT NULL REFERENCES trading_calendar(trade_date),
    symbol       TEXT NOT NULL REFERENCES stocks(symbol),
    shares       INT  NOT NULL CHECK (shares >= 0),
    close        NUMERIC(14,6) NOT NULL,
    market_value NUMERIC(16,4) NOT NULL,
    weight       DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (portfolio_id, trade_date, symbol)
);

CREATE TABLE portfolio_values (
    portfolio_id       TEXT NOT NULL REFERENCES portfolios(portfolio_id),
    trade_date         DATE NOT NULL REFERENCES trading_calendar(trade_date),
    holdings_value     NUMERIC(16,4) NOT NULL,
    cash               NUMERIC(16,4) NOT NULL CHECK (cash >= -0.000001),
    total_value        NUMERIC(16,4) NOT NULL,
    dividends_received NUMERIC(14,4) NOT NULL,
    fees               NUMERIC(10,2) NOT NULL,
    is_rebalance       BOOLEAN NOT NULL,
    daily_return       DOUBLE PRECISION,             -- NULL on the first day
    PRIMARY KEY (portfolio_id, trade_date)
);

-- Python-computed metrics, stored so SQL/BI can read them and so the
-- reconciliation can compare them to the SQL-computed versions.
CREATE TABLE calculated_metrics (
    entity_type  TEXT NOT NULL CHECK (entity_type IN ('stock', 'benchmark', 'sector', 'portfolio')),
    entity_id    TEXT NOT NULL,
    metric_name  TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    value        DOUBLE PRECISION,
    source       TEXT NOT NULL DEFAULT 'python',
    PRIMARY KEY (entity_type, entity_id, metric_name, period_start, period_end)
);
