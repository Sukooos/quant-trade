# 🌀 Antigravity Workflow
> *Bukan cara terbang,  
> tapi cara menolak jatuh.*

Workflow ini mendefinisikan **siklus hidup sistem quant trading Antigravity**  
dari nol sampai live, dengan satu prinsip utama:

**Jika sistem tidak jujur, sistem dihentikan.**

---

## 🧱 PHASE 0 — GROUNDING
> Sistem tidak boleh bergerak sebelum berpijak.

### Tujuan
Menjamin data dan lingkungan **stabil, lengkap, dan netral**.

### Aktivitas
- Kumpulkan OHLCV market data minimal **2–3 tahun**
- Timezone **UTC only**
- Validasi:
  - missing candle
  - duplicate timestamp
  - inconsistent volume
- Setup database schema
- Setup logging & error handling

### Output Wajib
- Dataset tervalidasi
- Tidak ada trading
- Tidak ada signal

### Hard Stop
Jika data tidak lengkap atau tidak konsisten → **STOP**

---

## 🔍 PHASE 1 — TRUTH DISCOVERY
> Sistem diuji, bukan dipercaya.

### Tujuan
Menentukan apakah **edge statistik benar-benar ada**.

### Aktivitas
- Backtest dengan:
  - parameter FIX
  - 1 pair
  - 1 strategy
- Tidak ada optimasi
- Tidak ada curve fitting
- Semua trade dicatat

### Metrics Wajib
- Expectancy
- Max Drawdown
- Profit Factor
- Equity Curve
- Trade Distribution

### Output Wajib
- Backtest report lengkap
- Trade log mentah

### Hard Stop
Jika:
- Expectancy ≤ 0
- Drawdown tidak bisa diterima secara psikologis

→ **STOP**

---

## ⏳ PHASE 2 — WALK FORWARD
> Waktu adalah penguji yang tidak bisa dibohongi.

### Tujuan
Menguji **stabilitas edge di waktu berbeda**.

### Aktivitas
- Split data:
  - Train: 6 bulan
  - Test: 1 bulan
- Geser window
- Ulangi beberapa siklus

### Evaluasi
- Konsistensi expectancy
- Perubahan drawdown
- Equity behavior antar periode

### Output Wajib
- Walk-forward summary
- Perbandingan antar window

### Hard Stop
Jika performa:
- tidak konsisten
- memburuk signifikan

→ **STOP**

---

## 🧪 PHASE 3 — PAPER REALITY
> Data live, uang palsu, ego asli.

### Tujuan
Memastikan **perilaku sistem live ≈ backtest**.

### Aktivitas
- Jalankan sistem dengan:
  - live market data
  - paper trading
- Tidak boleh ubah rule
- Logging penuh (signal, order, state)

### Monitoring
- Delay data
- Slippage
- Order rejection
- Execution mismatch

### Output Wajib
- Paper trading report
- Comparison vs backtest

### Hard Stop
Jika:
- behavior berbeda jauh dari backtest
- banyak state ambiguity

→ **INVESTIGATE sebelum lanjut**

---

## 🩸 PHASE 4 — SMALL BLOOD
> Sedikit darah lebih jujur dari seribu simulasi.

### Tujuan
Menguji **reaksi sistem dan manusia** dengan uang real.

### Aktivitas
- Live trading dengan:
  - risk sangat kecil (≤ 0.25%)
  - 1 posisi max
- Aktifkan semua kill-switch
- Tidak scale

### Fokus Evaluasi
- Drawdown real
- Reaksi mental operator
- Disiplin eksekusi

### Output Wajib
- Live trade log
- Daily PnL & DD report

### Hard Stop
Jika:
- aturan dilanggar
- operator mulai override sistem

→ **STOP**

---

## 🔇 PHASE 5 — SCALE WITH SILENCE
> Sistem sehat tidak perlu teriak.

### Tujuan
Scaling **tanpa mengubah karakter sistem**.

### Aktivitas
- Naikkan size perlahan
- Monitor:
  - expectancy
  - drawdown
  - error rate
- Tidak tambah strategy baru
- Tidak tweak parameter

### Prinsip
- Scale size, bukan kompleksitas
- Monitor risiko, bukan profit

### Hard Stop
Jika:
- drawdown melewati batas historis
- error meningkat
- kepercayaan pada sistem mulai goyah

→ **HALT & REVIEW**

---

## 🧠 ANTIGRAVITY LAWS

- Tidak trading adalah keputusan valid
- Data > opini
- Diam > asumsi
- Sistem tidak bertugas membuat kaya
- Sistem bertugas **tidak berbohong**

---

## 🔚 FINAL NOTE

Workflow ini **linear dan kejam**.  
Ia tidak peduli ambisi, ego, atau target bulanan.

Jika sistem lolos semua fase,  
profit bukan janji — tapi **kemungkinan yang jujur**.
