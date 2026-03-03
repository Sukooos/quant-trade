# PRD: Antigravity Quant Engine

> **Document Type:** Product Requirements Document  
> **Version:** 1.0  
> **Last Updated:** 2025-12-26  
> **Status:** Draft

---

## 1. PRODUCT OVERVIEW

### Identitas Sistem

| Atribut | Nilai |
|---------|-------|
| **Nama Sistem** | Antigravity Quant Engine |
| **Tipe** | Deterministic Quantitative Trading System |
| **Market** | Crypto Futures (BTCUSDT fokus awal) |
| **Mode** | Fully rule-based, non-ML, non-discretionary |

---

### Masalah yang Diselesaikan

**Manusia:**
- Emosional
- Inkonsisten  
- Tidak bisa mengulang keputusan yang sama 1.000 kali

**Sistem ini:**
- Dingin
- Berulang
- Jujur pada statistik

---

### Tujuan Utama

> **Bukan memaksimalkan profit.**  
> **Tapi meminimalkan kebohongan pada diri sendiri.**

---

## 2. NON-GOALS

> [!CAUTION]
> Bagian ini sama pentingnya dengan goals. Baca dengan serius.

Sistem ini **TIDAK**:

- ❌ Memprediksi harga
- ❌ Mencari winrate tinggi
- ❌ Menggunakan AI/ML untuk sinyal
- ❌ Adaptif secara dinamis
- ❌ "Belajar" dari loss terakhir

**Jika kamu mencari keajaiban, keluar sekarang.**

---

## 3. SUCCESS METRICS

Sistem dianggap **berhasil** jika memenuhi kriteria berikut:

| Metric | Target | Catatan |
|--------|--------|---------|
| **Expectancy** | ≥ 0.05R | Positif, bukan tinggi |
| **Max Drawdown** | < batas psikologis user | Didefinisikan per user |
| **Uptime tanpa intervensi** | ≥ 30 hari | Fully autonomous |
| **Reproducibility** | 100% | Semua keputusan bisa direproduksi ulang |

> [!IMPORTANT]
> **Profit adalah efek samping, bukan KPI utama.**

---

## 4. USER STORIES

### 4.1 Sebagai Operator

> *"Gua ingin tahu..."*

- [ ] Apakah bot hidup atau mati
- [ ] Apakah posisi aman atau harus dihentikan

### 4.2 Sebagai Engineer

> *"Gua ingin..."*

- [ ] Setiap keputusan bisa ditelusuri
- [ ] Tidak ada state misterius

### 4.3 Sebagai Manusia

> *"Gua ingin..."*

- [ ] Tidur tanpa mikirin chart

---

## 5. SYSTEM CONSTRAINTS

> [!NOTE]
> Bagian ini akan diisi setelah arsitektur sistem didefinisikan.

### 5.1 Data Layer
- TBD

### 5.2 Signal Layer
- TBD

### 5.3 Execution Layer
- TBD

### 5.4 Ops Layer
- TBD

---

## 6. RISK ACKNOWLEDGMENT

| Risk Category | Description | Mitigation |
|---------------|-------------|------------|
| **Market Risk** | Loss adalah bagian dari sistem | Position sizing, max drawdown limit |
| **Technical Risk** | System failure, latency | Monitoring, halt conditions |
| **Operator Risk** | Override manual saat panik | Strict protocol, no manual intervention |

---

## 7. ACCEPTANCE CRITERIA

Sistem siap production jika:

1. ✅ Semua rule terdokumentasi secara eksplisit
2. ✅ Backtest menunjukkan expectancy ≥ 0.05R
3. ✅ Paper trading 30 hari tanpa bug kritis
4. ✅ Logging lengkap untuk setiap keputusan
5. ✅ Halt condition teruji

---

## 8. APPENDIX

### A. Glossary

| Term | Definition |
|------|------------|
| **Expectancy** | (Win% × Avg Win) - (Loss% × Avg Loss), dalam unit R |
| **R** | Risk unit, nominal yang dirisikokan per trade |
| **Drawdown** | Penurunan equity dari peak ke trough |
| **Deterministic** | Output sama untuk input yang sama |

### B. References

- TBD

---

> *"Sistem yang baik tidak menjanjikan kemenangan, hanya menjanjikan kejujuran statistik."*
