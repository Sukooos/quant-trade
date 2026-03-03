# TECH SPEC: Antigravity Quant Engine

> **"MESIN TANPA IMAJINASI"**

> **Document Type:** Technical Specification  
> **Version:** 1.0  
> **Last Updated:** 2025-12-26  
> **Status:** Draft

---

## 1. SYSTEM ARCHITECTURE

Arsitektur berlapis, anti campur aduk.

```
┌─────────────────────┐
│    Market Data      │
└──────────┬──────────┘
           ↓
┌─────────────────────┐
│   Data Collector    │
└──────────┬──────────┘
           ↓
┌─────────────────────┐
│   Signal Engine     │
└──────────┬──────────┘
           ↓
┌─────────────────────┐
│    Risk Engine      │
└──────────┬──────────┘
           ↓
┌─────────────────────┐
│  Execution Engine   │
└──────────┬──────────┘
           ↓
┌─────────────────────┐
│      Exchange       │
└─────────────────────┘
```

> [!IMPORTANT]
> - Tidak ada loop emosional.
> - Tidak ada shortcut.

---

## 2. TECH STACK

### 2.1 Core

| Component | Technology | Version |
|-----------|------------|---------|
| Language | Python | 3.12+ (venv) |
| Data Processing | pandas, numpy | Latest stable |
| Exchange Abstraction | ccxt | Latest stable |
| Database Access | psycopg2 (raw SQL) | Latest stable |

### 2.2 Storage

| Database | TimescaleDB (PostgreSQL extension) |
|----------|-------------------------------------|

**Tables:**

| Table | Purpose |
|-------|---------|
| `candles` | OHLCV data storage |
| `signals` | Generated signals (immutable) |
| `orders` | Order history |
| `trades` | Executed trades |
| `risk_state` | Current risk status |

### 2.3 Ops

| Component | Technology | Purpose |
|-----------|------------|---------|
| Cache & Lock | Redis | Distributed lock, lightweight cache |
| Container | Docker + Docker Compose | Deployment |
| Scheduler | Cron / APScheduler | Task scheduling |

### 2.4 Observability (Opsional awal)

| Component | Technology |
|-----------|------------|
| Metrics | Grafana + Prometheus |
| Alerting | Telegram Bot |

---

## 3. DATA CONTRACT

> [!CAUTION]
> Data contract ini KETAT. Tidak ada toleransi.

### 3.1 Candle Schema

```python
@dataclass
class Candle:
    symbol: str          # e.g., "BTCUSDT"
    timeframe: str       # e.g., "1h", "4h"
    timestamp: datetime  # UTC, candle open time
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
```

### 3.2 Rules

| Rule | Enforcement |
|------|-------------|
| Candle CLOSE only | Tidak proses hingga candle tertutup |
| No partial candle | Reject jika `timestamp` belum valid |
| Timezone UTC | Semua timestamp dalam UTC |
| Data rusak → NO TRADE | Hard stop jika validasi gagal |

### 3.3 Validation

```python
def is_valid_candle(candle: Candle) -> bool:
    """
    Returns True only if:
    - All fields present
    - high >= low
    - high >= open, close
    - low <= open, close
    - volume >= 0
    - timestamp is closed candle
    """
    pass
```

---

## 4. SIGNAL SPECIFICATION

> **Signal adalah fakta, bukan saran.**

### 4.1 Signal Schema

```python
@dataclass
class Signal:
    symbol: str           # e.g., "BTCUSDT"
    timeframe: str        # e.g., "15m"
    bias: Literal["LONG", "SHORT", "FLAT"]
    z_score: float        # Mean reversion indicator
    atr: Decimal          # Average True Range
    timestamp: datetime   # UTC, signal generation time
```

### 4.2 HTF Filter (4H Timeframe)

| Parameter | Value | Description |
|-----------|-------|-------------|
| **Timeframe** | 4H | Higher timeframe for trend |
| **Indicator** | EMA | Exponential Moving Average |
| **Fast Period** | 50 | Short-term trend |
| **Slow Period** | 200 | Long-term trend |
| **Min Distance** | 0.1% | Minimum EMA separation |

**Rules:**
- `LONG`: EMA50 > EMA200 AND distance >= 0.1%
- `SHORT`: EMA50 < EMA200 AND distance >= 0.1%
- `FLAT`: distance < 0.1% → NO TRADE

### 4.3 LTF Mean Reversion (15M Timeframe)

| Parameter | Value | Description |
|-----------|-------|-------------|
| **Timeframe** | 15M | Lower timeframe for entries |
| **Lookback** | 20 | Z-score lookback period |
| **EMA Period** | 20 | Additional filter |
| **Z-score LONG** | ≤ -1.5 | Oversold threshold |
| **Z-score SHORT** | ≥ +1.5 | Overbought threshold |
| **Z-score EXIT** | ~0 | Mean reversion complete |

**Entry Rules:**
- LONG: `z_score <= -1.5` AND `Close < EMA20` AND `HTF_bias == LONG`
- SHORT: `z_score >= +1.5` AND `Close > EMA20` AND `HTF_bias == SHORT`

### 4.4 Signal Rules

| Rule | Description |
|------|-------------|
| **Immutable** | Signal disimpan, tidak boleh diubah |
| **No overwrite** | Signal lama tidak boleh ditimpa |
| **Append-only** | Database signals adalah append-only log |
| **Candle close only** | Evaluate only on closed candles |
| **No re-entry** | No re-entry on same candle |

### 4.5 Signal States

```
┌──────────────────────────────────────────┐
│                                          │
│   FLAT ←───────────────────→ LONG       │
│     ↑                           ↓        │
│     └───────── SHORT ←──────────┘        │
│                                          │
└──────────────────────────────────────────┘
```

---

## 5. EXECUTION RULES

### 5.1 Position Management

| Rule | Value | Rationale |
|------|-------|-----------|
| Max concurrent positions | 1 | Simplicity, risk control |
| Risk per trade | 0.5% of equity | Fixed fractional |
| SL calculation | ATR-based | Dynamic volatility adjustment |
| TP calculation | ATR-based | Dynamic volatility adjustment |

### 5.2 Order Management

| Rule | Implementation |
|------|----------------|
| Unique order ID | Setiap order punya `client_order_id` unik |
| Idempotent retry | Retry ≠ duplicate order |
| Uncertain state | Jika state tidak jelas → **DO NOTHING** |

### 5.3 Order Flow

```
Signal Generated
       ↓
   Check Position
       ↓
  ┌────┴────┐
  │ Has Pos │ ──→ Check Exit Condition
  └────┬────┘              ↓
       │            ┌──────┴──────┐
   No Position      │ Exit Signal │ ──→ Close Position
       ↓            └─────────────┘
   Risk Check
       ↓
  ┌────┴────┐
  │ Passed  │ ──→ Calculate Size → Place Order
  └────┬────┘
       │
   Failed → NO TRADE
```

### 5.4 Position Sizing Formula

```python
def calculate_position_size(
    equity: Decimal,
    risk_percent: Decimal,  # 0.005 = 0.5%
    entry_price: Decimal,
    stop_loss_price: Decimal
) -> Decimal:
    """
    size = (equity * risk_percent) / abs(entry - stop_loss)
    """
    risk_amount = equity * risk_percent
    stop_distance = abs(entry_price - stop_loss_price)
    
    if stop_distance == 0:
        return Decimal("0")
    
    return risk_amount / stop_distance
```

---

## 6. RISK & SAFETY

### 6.1 Kill-Switch Conditions

> [!WARNING]
> Jika salah satu kondisi terpenuhi, sistem HALT.

| Condition | Threshold | Action |
|-----------|-----------|--------|
| Daily loss | > X% (configurable) | HALT |
| API error streak | > N consecutive errors | HALT |
| Data staleness | > X menit tanpa update | HALT |

### 6.2 HALT State Behavior

```python
class HaltState:
    """
    Saat sistem dalam kondisi HALT:
    """
    can_entry: bool = False      # ❌ Tidak entry
    can_exit_manual: bool = False # ❌ Tidak exit manual
    can_observe: bool = True      # ✅ Hanya observasi
```

### 6.3 State Machine

```
                    ┌─────────────┐
                    │   RUNNING   │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              ↓            ↓            ↓
        Daily Loss    API Error    Data Stale
              │            │            │
              └────────────┼────────────┘
                           ↓
                    ┌─────────────┐
                    │    HALT     │
                    └──────┬──────┘
                           │
                    Manual Reset
                           │
                           ↓
                    ┌─────────────┐
                    │   RUNNING   │
                    └─────────────┘
```

---

## 7. DATABASE SCHEMA

### 7.1 Table: `candles`

```sql
CREATE TABLE candles (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    open DECIMAL(20, 8) NOT NULL,
    high DECIMAL(20, 8) NOT NULL,
    low DECIMAL(20, 8) NOT NULL,
    close DECIMAL(20, 8) NOT NULL,
    volume DECIMAL(20, 8) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(symbol, timeframe, timestamp)
);
```

### 7.2 Table: `signals`

```sql
CREATE TABLE signals (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    bias VARCHAR(10) NOT NULL CHECK (bias IN ('LONG', 'SHORT', 'FLAT')),
    z_score DECIMAL(10, 4) NOT NULL,
    atr DECIMAL(20, 8) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
    
    -- No UPDATE allowed, append-only
);
```

### 7.3 Table: `orders`

```sql
CREATE TABLE orders (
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
    status VARCHAR(20) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 7.4 Table: `trades`

```sql
CREATE TABLE trades (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL,
    quantity DECIMAL(20, 8) NOT NULL,
    entry_price DECIMAL(20, 8) NOT NULL,
    exit_price DECIMAL(20, 8),
    pnl DECIMAL(20, 8),
    pnl_percent DECIMAL(10, 4),
    entry_time TIMESTAMPTZ NOT NULL,
    exit_time TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL
);
```

### 7.5 Table: `risk_state`

```sql
CREATE TABLE risk_state (
    id SERIAL PRIMARY KEY,
    date DATE NOT NULL UNIQUE,
    daily_pnl DECIMAL(20, 8) DEFAULT 0,
    daily_trades INTEGER DEFAULT 0,
    is_halted BOOLEAN DEFAULT FALSE,
    halt_reason VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

---

## 8. CONFIGURATION

### 8.1 Environment Variables

```bash
# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/antigravity

# Redis
REDIS_URL=redis://localhost:6379/0

# Exchange
EXCHANGE_NAME=binance
EXCHANGE_API_KEY=xxx
EXCHANGE_SECRET=xxx
EXCHANGE_TESTNET=true

# Trading
SYMBOL=BTCUSDT
TIMEFRAME_HTF=4h
TIMEFRAME_LTF=1h
RISK_PER_TRADE=0.005

# Risk
MAX_DAILY_LOSS_PERCENT=0.02
MAX_API_ERRORS=5
DATA_STALE_MINUTES=10

# Alerting
TELEGRAM_BOT_TOKEN=xxx
TELEGRAM_CHAT_ID=xxx
```

---

## 9. DIRECTORY STRUCTURE

```
antigravity/
├── docs/
│   ├── PRD.md
│   └── TECH_SPEC.md
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── candle.py
│   │   ├── signal.py
│   │   ├── order.py
│   │   └── trade.py
│   ├── collectors/
│   │   ├── __init__.py
│   │   └── candle_collector.py
│   ├── engines/
│   │   ├── __init__.py
│   │   ├── signal_engine.py
│   │   ├── risk_engine.py
│   │   └── execution_engine.py
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── candle_repo.py
│   │   ├── signal_repo.py
│   │   └── order_repo.py
│   └── utils/
│       ├── __init__.py
│       └── logger.py
├── tests/
│   └── ...
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── .env.example
```

---

## 10. INVARIANTS (TIDAK BOLEH DILANGGAR)

> [!CAUTION]
> Jika salah satu invariant dilanggar, sistem HARUS berhenti.

| # | Invariant |
|---|-----------|
| 1 | Signal tidak boleh diubah setelah disimpan |
| 2 | Tidak ada partial candle yang diproses |
| 3 | Maksimal 1 posisi aktif |
| 4 | Setiap order punya client_order_id unik |
| 5 | State tidak jelas = DO NOTHING |
| 6 | HALT = no entry, no manual exit |

---

> *"Mesin ini tidak punya harapan. Mesin ini tidak punya ketakutan. Mesin ini hanya punya aturan."*
