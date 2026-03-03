# Antigravity Quant Engine

> **"Mesin Tanpa Imajinasi"**

Deterministic Quantitative Trading System untuk Crypto Futures (BTCUSDT).

## Prinsip Utama

- **Tidak memprediksi harga**
- **Tidak menggunakan AI/ML**
- **Tidak adaptif secara dinamis**
- **Jujur pada statistik**

> Profit adalah efek samping, bukan KPI utama.

## Quick Start

### Prerequisites

- Python 3.12+
- PostgreSQL 15+
- Redis 7+
- Docker & Docker Compose (optional)

### Setup

```bash
# Clone repository
git clone <repo-url>
cd quant-trade

# Create virtual environment
python -m venv venv

# Activate venv
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp .env.example .env
# Edit .env with your configuration

# Start infrastructure (Docker)
docker-compose up -d

# Run database migrations
psql -U postgres -d antigravity -f migrations/001_initial_schema.sql
```

### Project Structure

```
quant-trade/
├── docs/                    # Documentation
│   ├── PRD.md
│   ├── TECH_SPEC.md
│   └── workflows-antigravity.md
├── src/                     # Source code
│   ├── models/              # Data models
│   ├── collectors/          # Data collection
│   ├── engines/             # Signal, Risk, Execution
│   ├── repositories/        # Database access (raw SQL)
│   └── utils/               # Utilities
├── tests/                   # Test suite
├── scripts/                 # Utility scripts
├── migrations/              # Database migrations
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Documentation

- [PRD](docs/PRD.md) - Product Requirements
- [Tech Spec](docs/TECH_SPEC.md) - Technical Specification
- [Workflow](docs/workflows-antigravity.md) - System Lifecycle

## Success Metrics

| Metric | Target |
|--------|--------|
| Expectancy | ≥ 0.05R |
| Max Drawdown | < psychological limit |
| Uptime | ≥ 30 days |
| Reproducibility | 100% |

## License

Private - All rights reserved.

---

> *"Sistem yang baik tidak menjanjikan kemenangan, hanya menjanjikan kejujuran statistik."*
