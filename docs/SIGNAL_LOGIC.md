# SIGNAL LOGIC SPECIFICATION

> **Document Type:** Signal Logic Specification  
> **Version:** 1.0  
> **Last Updated:** 2025-12-26  
> **Status:** Approved

---

## Overview

Sistem signal terdiri dari 2 layer:

1. **HTF Filter (4H)** → Menentukan bias pasar (LONG/SHORT/FLAT)
2. **LTF Mean Reversion (15M)** → Entry trigger berdasarkan z-score

```
HTF Filter (4H)
     ↓
   BIAS: LONG | SHORT | FLAT
     ↓
LTF Mean Reversion (15M)
     ↓
   ENTRY SIGNAL
```

---

## 1. HTF FILTER (Higher Time Frame)

> *"Ini buat nentuin bias pasar. Keras. Deterministik. Ga pake drama."*

### Parameters

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **Timeframe** | 4H | Cukup smooth, tidak terlalu noise |
| **Indicator** | EMA | Exponential Moving Average |
| **Fast Period** | 50 | Short-term trend |
| **Slow Period** | 200 | Long-term trend |
| **Min Distance** | 0.1% | Minimum EMA separation |

### Rules

| Condition | Bias | Action |
|-----------|------|--------|
| `EMA50 > EMA200` AND `distance >= 0.1%` | **LONG** | Allow long entries only |
| `EMA50 < EMA200` AND `distance >= 0.1%` | **SHORT** | Allow short entries only |
| `abs((EMA50 - EMA200) / EMA200) < 0.1%` | **FLAT** | NO TRADE |

### Distance Formula

```python
distance_pct = abs((ema50 - ema200) / ema200) * 100
is_clear_trend = distance_pct >= 0.1
```

### Evaluation Rules

- ✅ Evaluate on **candle close only**
- ✅ Use **4H timeframe**
- ❌ No partial candles
- ❌ No intra-candle evaluation

---

## 2. LTF MEAN REVERSION (Lower Time Frame)

> *"Ini mesin entry. Probabilitas. Bukan prediksi."*

### Parameters

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **Timeframe** | 15M | Granular enough for entries |
| **Lookback** | 20 | Stabil tanpa lag berlebihan |
| **EMA Period** | 20 | Matches lookback for consistency |
| **Z-score Entry (LONG)** | ≤ -1.5 | Oversold threshold |
| **Z-score Entry (SHORT)** | ≥ +1.5 | Overbought threshold |
| **Z-score Exit** | 0 | Mean reversion complete |

### Z-Score Formula

```python
# Price data for lookback period
prices = close_prices[-lookback:]

# Calculate z-score
mean = prices.mean()
std = prices.std()

if std == 0:
    z_score = 0  # Flat market, no deviation
else:
    z_score = (current_close - mean) / std
```

### Entry Rules

| HTF Bias | LTF Condition | Additional Filter | Action |
|----------|---------------|-------------------|--------|
| LONG | `z_score <= -1.5` | `Close < EMA20` | **ENTER LONG** |
| SHORT | `z_score >= +1.5` | `Close > EMA20` | **ENTER SHORT** |
| FLAT | Any | Any | **NO TRADE** |

### Exit Rules

| Condition | Action |
|-----------|--------|
| `z_score` returns to ~0 | Exit position (mean reached) |
| Stop Loss hit | Exit position |
| Take Profit hit | Exit position |
| HTF Bias flips | Do NOT exit, but block new entries |

### Evaluation Rules

- ✅ Entry only on **candle close**
- ✅ Use **15M timeframe**
- ❌ No partial candles
- ❌ No re-entry on same candle

---

## 3. IMPLICIT RULES (MANDATORY)

> *"Masukin ini ke logic, bukan cuma ke kepala lu."*

| Rule | Enforcement |
|------|-------------|
| Max 1 posisi aktif | Hard coded, no exceptions |
| No re-entry di candle yang sama | Track last entry candle timestamp |
| HTF bias berubah → tidak entry baru | Check HTF before every LTF signal |
| Data candle missing → skip | Validate data before processing |

---

## 4. STOP LOSS & TAKE PROFIT

### Parameters

| Parameter | Value | Formula |
|-----------|-------|---------|
| **ATR Period** | 14 | Standard |
| **SL Multiplier** | 1.5 | `SL = Entry ± (1.5 × ATR)` |
| **TP Multiplier** | 2.0 | `TP = Entry ± (2.0 × ATR)` |

### Calculation

```python
# For LONG
stop_loss = entry_price - (atr * 1.5)
take_profit = entry_price + (atr * 2.0)

# For SHORT
stop_loss = entry_price + (atr * 1.5)
take_profit = entry_price - (atr * 2.0)
```

### Risk:Reward Ratio

```
RR = TP_distance / SL_distance = 2.0 / 1.5 = 1.33R
```

---

## 5. DECISION FLOW

```
┌─────────────────────────────────────────────────┐
│            NEW 15M CANDLE CLOSE                 │
└─────────────────────┬───────────────────────────┘
                      ↓
┌─────────────────────────────────────────────────┐
│          CHECK: Has Open Position?              │
└─────────────────────┬───────────────────────────┘
                      ↓
           ┌──────────┴──────────┐
           │ YES                 │ NO
           ↓                     ↓
┌──────────────────┐   ┌─────────────────────────┐
│ Check Exit       │   │ Get HTF Bias (4H)       │
│ - Z-score → 0?   │   └───────────┬─────────────┘
│ - SL/TP hit?     │               ↓
└──────────────────┘   ┌─────────────────────────┐
                       │ Bias = FLAT?            │
                       └───────────┬─────────────┘
                                   ↓
                        ┌──────────┴──────────┐
                        │ YES                 │ NO
                        ↓                     ↓
               ┌────────────────┐   ┌─────────────────┐
               │ NO TRADE       │   │ Calculate LTF   │
               │ (trend unclear)│   │ Z-Score         │
               └────────────────┘   └────────┬────────┘
                                             ↓
                                   ┌─────────────────────┐
                                   │ Check Entry Signal  │
                                   │ LONG: z≤-1.5,C<EMA  │
                                   │ SHORT: z≥+1.5,C>EMA │
                                   └────────┬────────────┘
                                            ↓
                                 ┌──────────┴──────────┐
                                 │ Signal?            │ No Signal
                                 ↓                    ↓
                        ┌────────────────┐   ┌────────────────┐
                        │ PLACE ORDER    │   │ WAIT           │
                        │ - Size (risk)  │   └────────────────┘
                        │ - SL (ATR)     │
                        │ - TP (ATR)     │
                        └────────────────┘
```

---

## 6. RATIONALE

> *"Kenapa nilai ini?"*

| Choice | Reason |
|--------|--------|
| EMA 50/200 | Trend filter paling tua tapi paling jujur |
| Z ±1.5 | Sweet spot mean reversion, ga terlalu sering, ga terlalu jarang |
| Lookback 20 | Cukup stabil tanpa lag berlebihan |
| ATR 14 | Industry standard, battle-tested |

**Ini baseline ilmiah, bukan final form. Tapi layak diuji.**

---

## 7. EDGE CASES

| Scenario | Behavior |
|----------|----------|
| EMA data insufficient (< 200 candles) | NO TRADE, wait for data |
| Z-score std = 0 (flat market) | NO TRADE |
| Missing candle in sequence | Skip, log warning |
| HTF bias flips while in position | Hold position, block new entries |
| Multiple signals same candle | Take first signal only |

---

> *"Sistem ini tidak memprediksi. Sistem ini menunggu kondisi yang sudah didefinisikan."*
