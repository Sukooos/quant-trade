-- ============================================
-- Antigravity Quant Engine - Initial Schema
-- Version: 001
-- Database: TimescaleDB (PostgreSQL extension)
-- ============================================

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ============================================
-- Candles table (OHLCV data) - HYPERTABLE
-- ============================================

CREATE TABLE IF NOT EXISTS candles (
    id SERIAL,
    symbol VARCHAR(20) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    open DECIMAL(20, 8) NOT NULL,
    high DECIMAL(20, 8) NOT NULL,
    low DECIMAL(20, 8) NOT NULL,
    close DECIMAL(20, 8) NOT NULL,
    volume DECIMAL(20, 8) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    -- Primary key includes timestamp for hypertable
    PRIMARY KEY (symbol, timeframe, timestamp)
);

-- Convert to hypertable (optimized for time-series queries)
-- Chunk interval: 1 week for efficient storage
SELECT create_hypertable(
    'candles', 
    'timestamp',
    chunk_time_interval => INTERVAL '1 week',
    if_not_exists => TRUE
);

-- Create index for faster queries
CREATE INDEX IF NOT EXISTS idx_candles_symbol_tf 
ON candles(symbol, timeframe, timestamp DESC);

-- Enable compression for older data (saves storage)
ALTER TABLE candles SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol, timeframe'
);

-- Add compression policy: compress chunks older than 30 days
SELECT add_compression_policy('candles', INTERVAL '30 days', if_not_exists => TRUE);


-- ============================================
-- Signals table (Append-only, immutable)
-- ============================================

CREATE TABLE IF NOT EXISTS signals (
    id SERIAL,
    symbol VARCHAR(20) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    bias VARCHAR(10) NOT NULL CHECK (bias IN ('LONG', 'SHORT', 'FLAT')),
    z_score DECIMAL(10, 4) NOT NULL,
    atr DECIMAL(20, 8) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (id, timestamp)
    
    -- NOTE: No UPDATE allowed on this table (append-only)
);

-- Convert signals to hypertable
SELECT create_hypertable(
    'signals', 
    'timestamp',
    chunk_time_interval => INTERVAL '1 week',
    if_not_exists => TRUE
);

-- Index for signal queries
CREATE INDEX IF NOT EXISTS idx_signals_lookup 
ON signals(symbol, timeframe, timestamp DESC);


-- ============================================
-- Orders table
-- ============================================

CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    client_order_id VARCHAR(50) UNIQUE NOT NULL,
    exchange_order_id VARCHAR(50),
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL CHECK (side IN ('BUY', 'SELL')),
    order_type VARCHAR(20) NOT NULL,
    quantity DECIMAL(20, 8) NOT NULL,
    price DECIMAL(20, 8),
    stop_loss DECIMAL(20, 8),
    take_profit DECIMAL(20, 8),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    error_message TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for order lookups
CREATE INDEX IF NOT EXISTS idx_orders_client_id 
ON orders(client_order_id);

CREATE INDEX IF NOT EXISTS idx_orders_status 
ON orders(status);


-- ============================================
-- Trades table
-- ============================================

CREATE TABLE IF NOT EXISTS trades (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity DECIMAL(20, 8) NOT NULL,
    entry_price DECIMAL(20, 8) NOT NULL,
    exit_price DECIMAL(20, 8),
    stop_loss DECIMAL(20, 8),
    take_profit DECIMAL(20, 8),
    pnl DECIMAL(20, 8),
    pnl_percent DECIMAL(10, 4),
    pnl_r DECIMAL(10, 4),  -- PnL in R units
    entry_time TIMESTAMPTZ NOT NULL,
    exit_time TIMESTAMPTZ,
    exit_reason VARCHAR(50),  -- SL, TP, SIGNAL, MANUAL
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED'))
);

-- Index for trade queries
CREATE INDEX IF NOT EXISTS idx_trades_status 
ON trades(status);

CREATE INDEX IF NOT EXISTS idx_trades_entry_time 
ON trades(entry_time DESC);


-- ============================================
-- Risk State table (Daily tracking)
-- ============================================

CREATE TABLE IF NOT EXISTS risk_state (
    id SERIAL PRIMARY KEY,
    date DATE NOT NULL UNIQUE,
    starting_equity DECIMAL(20, 8),
    current_equity DECIMAL(20, 8),
    daily_pnl DECIMAL(20, 8) DEFAULT 0,
    daily_pnl_percent DECIMAL(10, 4) DEFAULT 0,
    daily_trades INTEGER DEFAULT 0,
    is_halted BOOLEAN DEFAULT FALSE,
    halt_reason VARCHAR(100),
    halt_time TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);


-- ============================================
-- System State table (Runtime state)
-- ============================================

CREATE TABLE IF NOT EXISTS system_state (
    id SERIAL PRIMARY KEY,
    key VARCHAR(50) UNIQUE NOT NULL,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Insert default system state
INSERT INTO system_state (key, value) VALUES 
    ('status', 'STOPPED'),
    ('last_heartbeat', NOW()::TEXT),
    ('current_position', 'NONE')
ON CONFLICT (key) DO NOTHING;


-- ============================================
-- Trigger: Update timestamp on row update
-- ============================================

CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply trigger to relevant tables
CREATE TRIGGER update_orders_updated_at
    BEFORE UPDATE ON orders
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER update_risk_state_updated_at
    BEFORE UPDATE ON risk_state
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER update_system_state_updated_at
    BEFORE UPDATE ON system_state
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at();


-- ============================================
-- Prevent UPDATE on signals table (immutable)
-- ============================================

CREATE OR REPLACE FUNCTION prevent_signal_update()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Signals are immutable. UPDATE not allowed.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER prevent_signals_update
    BEFORE UPDATE ON signals
    FOR EACH ROW
    EXECUTE FUNCTION prevent_signal_update();


-- ============================================
-- TimescaleDB Continuous Aggregates (Optional)
-- Pre-computed rollups for faster queries
-- ============================================

-- Hourly OHLCV rollup from 1m candles (if using 1m data)
-- CREATE MATERIALIZED VIEW candles_1h
-- WITH (timescaledb.continuous) AS
-- SELECT
--     time_bucket('1 hour', timestamp) AS bucket,
--     symbol,
--     first(open, timestamp) AS open,
--     max(high) AS high,
--     min(low) AS low,
--     last(close, timestamp) AS close,
--     sum(volume) AS volume
-- FROM candles
-- WHERE timeframe = '1m'
-- GROUP BY bucket, symbol
-- WITH NO DATA;

-- SELECT add_continuous_aggregate_policy('candles_1h',
--     start_offset => INTERVAL '3 hours',
--     end_offset => INTERVAL '1 hour',
--     schedule_interval => INTERVAL '1 hour');


-- ============================================
-- Data Retention Policy (Optional)
-- Keep raw candle data for 2 years
-- ============================================

-- SELECT add_retention_policy('candles', INTERVAL '2 years', if_not_exists => TRUE);
