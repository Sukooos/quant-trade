# 📜 PRD v2 — ANTIGRAVITY QUANT SYSTEM
> *Versi dua tidak terbang lebih tinggi.  
Ia jatuh lebih jarang.*

---

## 1. PRODUCT OVERVIEW

**Nama Sistem**: Antigravity Quant Engine v2  
**Tipe**: Multi-Strategy, Regime-Aware Quantitative Trading System  
**Market**: Crypto Futures (BTCUSDT primary)  
**Mode**: Deterministic, rule-based, non-ML  

### Problem Statement
Versi v1:
- profit **jika** market cocok
- diam **jika** market berubah drastis

v2 hadir untuk:
- mengenali **kondisi market**
- memilih **edge yang tepat**
- menurunkan risiko saat sistem “tidak pintar”

---

## 2. DESIGN PHILOSOPHY (WAJIB PEGANG)

- Kompleksitas ditambah **hanya jika** mengurangi risiko
- Semua keputusan harus bisa dijelaskan
- Sistem boleh bodoh, tapi **harus sadar kapan bodoh**
- Tidak ada komponen “black box”

---

## 3. NON-GOALS (TETAP TIDAK)

Sistem ini **tidak**:
- memprediksi harga masa depan
- menggunakan deep learning / RL
- melakukan auto-optimasi live
- mengejar winrate tinggi
- beradaptasi tanpa kontrol manusia

---

## 4. WHAT’S NEW IN v2 (UPGRADE INTI)

### 4.1 Market Regime Layer (BARU)
Sistem sekarang mengenali **konteks market** sebelum bertindak.

**Regime yang dikenali:**
- Low Volatility
- High Volatility
- Strong Trend
- Sideways / Chop

Regime ditentukan via:
- ATR percentile
- Trend strength (EMA slope)
- Volatility compression/expansion

Jika regime tidak jelas → **NO TRADE**

---

### 4.2 Multi-Strategy Portfolio (MAX 2)
v2 mendukung **lebih dari satu edge**, tapi terbatas.

**Strategy Pool:**
1. Mean Reversion (v1 strategy)
2. Trend Continuation / Breakout (baru)

**Aturan keras:**
- 1 strategy aktif per waktu
- Tidak ada overlap posisi
- Strategy dipilih berdasarkan regime

---

### 4.3 Strategy Selector (Rule-Based)
Selector **bukan ML**.

Contoh logika:
- Low vol + sideways → Mean Reversion
- High vol + strong trend → Trend Strategy
- Ambigu → No Trade

Selector **harus deterministic**.

---

### 4.4 Adaptive Risk Engine
Risk tidak lagi statis.

**Upgrade risk behavior:**
- Risk turun saat drawdown naik
- Risk disesuaikan dengan volatility regime
- Exposure dibatasi antar strategy

Tujuan:
- memperpanjang umur sistem
- menekan tail risk

---

## 5. SYSTEM ARCHITECTURE v2

[ Market Data ]
↓
[ Data Collector ]
↓
[ Regime Detection Engine ]
↓
[ Strategy Selector ]
↓
[ Signal Engine ]
↓
[ Adaptive Risk Engine ]
↓
[ Execution Engine ]
↓
[ Exchange ]


Tidak ada shortcut.  
Tidak ada “feeling override”.

---

## 6. DATA & FEATURE EXPANSION

### Data Baru (Optional, Read-Only)
- Funding Rate
- Open Interest
- Volatility metrics (derived)

**Catatan:**
Data ini **tidak** dipakai untuk prediksi,
hanya untuk **filter dan konteks**.

---

## 7. EXECUTION & SAFETY (LEBIH KETAT)

### Execution
- Slippage tracking
- Order retry dengan idempotency
- Position reconciliation loop

### Safety
Kill-switch aktif jika:
- Drawdown melewati batas dinamis
- Regime berubah ekstrem intra-trade
- Error teknis beruntun

Saat halt:
- Tidak entry baru
- Tidak ganti strategy
- Observasi saja

---

## 8. RESEARCH & VALIDATION PIPELINE v2

### Wajib dilakukan:
- Backtest per-strategy
- Backtest per-regime
- Walk-forward per-regime
- Correlation test antar strategy

Jika strategy:
- profit sendiri tapi rusak saat digabung → **DROP**

---

## 9. GOVERNANCE & CHANGE MANAGEMENT

v2 memperkenalkan **disiplin perubahan**.

- Rule freeze sebelum live
- Semua perubahan:
  - tercatat
  - bisa rollback
- Tidak ada hotfix emosional

---

## 10. SUCCESS METRICS v2

Sistem dianggap sehat jika:
- Expectancy portfolio positif
- Drawdown lebih rendah dari v1
- Waktu no-trade meningkat (ini bagus)
- Sistem bisa idle tanpa “gatal entry”

---

## 11. FAILURE CONDITIONS (NO DEBATE)

Sistem harus dihentikan jika:
- Regime detection tidak stabil
- Strategy saling meniadakan edge
- Kompleksitas > kemampuan observasi

Lebih baik sederhana dan hidup
daripada kompleks dan mati pelan-pelan.

---

## 12. FINAL PRINCIPLE

> v1 membuktikan edge ada  
> v2 memastikan edge **tidak dipaksa bekerja**  

> Sistem tidak perlu pintar setiap hari  
> Sistem hanya perlu **tidak bodoh terlalu lama**

---

## 🔚 END OF PRD v2
gua bisa bikinin Regime Detection Spec detail

atau Decision Table Strategy Selector

atau risk engine v2 pseudo-math

atau diagram state machine v2

