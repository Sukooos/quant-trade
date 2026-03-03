"""
Configuration Management

Loads environment variables and provides typed configuration.
"""

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


# Load .env file
load_dotenv()


@dataclass(frozen=True)
class DatabaseConfig:
    """Database connection configuration."""
    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def connection_string(self) -> str:
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"


@dataclass(frozen=True)
class RedisConfig:
    """Redis connection configuration."""
    host: str
    port: int
    db: int

    @property
    def url(self) -> str:
        return f"redis://{self.host}:{self.port}/{self.db}"


@dataclass(frozen=True)
class ExchangeConfig:
    """Exchange API configuration."""
    name: str
    api_key: str
    secret: str
    testnet: bool


@dataclass(frozen=True)
class TradingConfig:
    """Trading parameters."""
    symbol: str
    timeframe_htf: str
    timeframe_ltf: str
    risk_per_trade: Decimal


@dataclass(frozen=True)
class RiskConfig:
    """Risk management parameters."""
    max_daily_loss_percent: Decimal
    max_api_errors: int
    data_stale_minutes: int


@dataclass(frozen=True)
class TelegramConfig:
    """Telegram alerting configuration."""
    bot_token: Optional[str]
    chat_id: Optional[str]

    @property
    def is_enabled(self) -> bool:
        return bool(self.bot_token and self.chat_id)


@dataclass(frozen=True)
class Config:
    """Main configuration container."""
    database: DatabaseConfig
    redis: RedisConfig
    exchange: ExchangeConfig
    trading: TradingConfig
    risk: RiskConfig
    telegram: TelegramConfig
    log_level: str
    log_file: Optional[str]


def load_config() -> Config:
    """Load configuration from environment variables."""
    
    def get_env(key: str, default: Optional[str] = None, required: bool = True) -> str:
        value = os.getenv(key, default)
        if required and value is None:
            raise ValueError(f"Required environment variable {key} is not set")
        return value or ""

    def get_decimal(key: str, default: str) -> Decimal:
        return Decimal(get_env(key, default, required=False))

    def get_int(key: str, default: str) -> int:
        return int(get_env(key, default, required=False))

    def get_bool(key: str, default: str) -> bool:
        return get_env(key, default, required=False).lower() in ("true", "1", "yes")

    return Config(
        database=DatabaseConfig(
            host=get_env("DATABASE_HOST", "localhost", required=False),
            port=get_int("DATABASE_PORT", "5432"),
            name=get_env("DATABASE_NAME", "antigravity", required=False),
            user=get_env("DATABASE_USER", "postgres", required=False),
            password=get_env("DATABASE_PASSWORD", "", required=False),
        ),
        redis=RedisConfig(
            host=get_env("REDIS_HOST", "localhost", required=False),
            port=get_int("REDIS_PORT", "6379"),
            db=get_int("REDIS_DB", "0"),
        ),
        exchange=ExchangeConfig(
            name=get_env("EXCHANGE_NAME", "binance", required=False),
            api_key=get_env("EXCHANGE_API_KEY", "", required=False),
            secret=get_env("EXCHANGE_SECRET", "", required=False),
            testnet=get_bool("EXCHANGE_TESTNET", "true"),
        ),
        trading=TradingConfig(
            symbol=get_env("SYMBOL", "BTCUSDT", required=False),
            timeframe_htf=get_env("TIMEFRAME_HTF", "4h", required=False),
            timeframe_ltf=get_env("TIMEFRAME_LTF", "1h", required=False),
            risk_per_trade=get_decimal("RISK_PER_TRADE", "0.005"),
        ),
        risk=RiskConfig(
            max_daily_loss_percent=get_decimal("MAX_DAILY_LOSS_PERCENT", "0.02"),
            max_api_errors=get_int("MAX_API_ERRORS", "5"),
            data_stale_minutes=get_int("DATA_STALE_MINUTES", "10"),
        ),
        telegram=TelegramConfig(
            bot_token=get_env("TELEGRAM_BOT_TOKEN", None, required=False) or None,
            chat_id=get_env("TELEGRAM_CHAT_ID", None, required=False) or None,
        ),
        log_level=get_env("LOG_LEVEL", "INFO", required=False),
        log_file=get_env("LOG_FILE", None, required=False) or None,
    )


# Singleton config instance
_config: Optional[Config] = None


def get_config() -> Config:
    """Get configuration singleton."""
    global _config
    if _config is None:
        _config = load_config()
    return _config
