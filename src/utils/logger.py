"""
Logging Utilities

Structured logging for all system components.
"""

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class StructuredFormatter(logging.Formatter):
    """Custom formatter with structured output."""
    
    def format(self, record: logging.LogRecord) -> str:
        # Add UTC timestamp
        record.utc_time = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        # Format the message
        if hasattr(record, 'trade_id'):
            return f"[{record.utc_time}] [{record.levelname}] [{record.name}] [trade:{record.trade_id}] {record.getMessage()}"
        elif hasattr(record, 'signal_id'):
            return f"[{record.utc_time}] [{record.levelname}] [{record.name}] [signal:{record.signal_id}] {record.getMessage()}"
        else:
            return f"[{record.utc_time}] [{record.levelname}] [{record.name}] {record.getMessage()}"


def setup_logging(
    level: str = "INFO",
    log_file: Optional[str] = None,
) -> None:
    """
    Setup logging configuration.
    
    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Optional file path for log output
    """
    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))
    
    # Remove existing handlers
    root_logger.handlers.clear()
    
    # Create formatter
    formatter = StructuredFormatter()
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # File handler (optional)
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance for a component.
    
    Args:
        name: Logger name (usually module name)
        
    Returns:
        Logger instance
    """
    return logging.getLogger(name)


class TradeLogger:
    """
    Specialized logger for trade decisions.
    
    Every trade decision MUST be logged with full context.
    """
    
    def __init__(self):
        self.logger = get_logger("trade")
    
    def log_signal(
        self,
        symbol: str,
        timeframe: str,
        bias: str,
        z_score: float,
        atr: float,
    ) -> None:
        """Log signal generation."""
        self.logger.info(
            f"SIGNAL | symbol={symbol} | tf={timeframe} | bias={bias} | "
            f"z_score={z_score:.4f} | atr={atr:.8f}"
        )
    
    def log_entry(
        self,
        symbol: str,
        side: str,
        price: float,
        size: float,
        sl: float,
        tp: float,
        client_order_id: str,
    ) -> None:
        """Log trade entry."""
        self.logger.info(
            f"ENTRY | symbol={symbol} | side={side} | price={price:.2f} | "
            f"size={size:.8f} | sl={sl:.2f} | tp={tp:.2f} | "
            f"order_id={client_order_id}"
        )
    
    def log_exit(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        exit_price: float,
        pnl: float,
        pnl_r: float,
        reason: str,
    ) -> None:
        """Log trade exit."""
        self.logger.info(
            f"EXIT | symbol={symbol} | side={side} | "
            f"entry={entry_price:.2f} | exit={exit_price:.2f} | "
            f"pnl={pnl:.2f} | pnl_r={pnl_r:.2f}R | reason={reason}"
        )
    
    def log_halt(self, reason: str) -> None:
        """Log system halt."""
        self.logger.warning(f"HALT | reason={reason}")
    
    def log_skip(self, reason: str) -> None:
        """Log skipped trade opportunity."""
        self.logger.info(f"SKIP | reason={reason}")


# Singleton trade logger
_trade_logger: Optional[TradeLogger] = None


def get_trade_logger() -> TradeLogger:
    """Get trade logger singleton."""
    global _trade_logger
    if _trade_logger is None:
        _trade_logger = TradeLogger()
    return _trade_logger
