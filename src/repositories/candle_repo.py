"""
Candle Repository

Raw SQL operations for candle data.
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from src.db import get_database
from src.models.candle import Candle, validate_candle_or_raise
from src.utils.logger import get_logger


logger = get_logger(__name__)


class CandleRepository:
    """
    Repository for candle data operations.
    
    All operations use raw SQL.
    """
    
    def __init__(self):
        self.db = get_database()
    
    def save(self, candle: Candle) -> None:
        """
        Save a single candle.
        
        Will validate candle before saving.
        Uses INSERT ... ON CONFLICT DO NOTHING for idempotency.
        
        Args:
            candle: Candle to save
            
        Raises:
            CandleValidationError: If candle validation fails
        """
        # Validate first
        validate_candle_or_raise(candle)
        
        query = """
            INSERT INTO candles (symbol, timeframe, timestamp, open, high, low, close, volume)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
        """
        
        self.db.execute(query, (
            candle.symbol,
            candle.timeframe,
            candle.timestamp,
            candle.open,
            candle.high,
            candle.low,
            candle.close,
            candle.volume,
        ))
    
    def save_many(self, candles: List[Candle]) -> int:
        """
        Save multiple candles.
        
        Args:
            candles: List of candles to save
            
        Returns:
            Number of candles successfully saved
        """
        saved = 0
        for candle in candles:
            try:
                self.save(candle)
                saved += 1
            except Exception as e:
                logger.warning(f"Failed to save candle {candle.timestamp}: {e}")
        
        return saved
    
    def get_latest(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 1,
    ) -> List[Candle]:
        """
        Get latest candles.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            limit: Maximum number of candles to return
            
        Returns:
            List of candles, newest first
        """
        query = """
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume
            FROM candles
            WHERE symbol = %s AND timeframe = %s
            ORDER BY timestamp DESC
            LIMIT %s
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe, limit))
        return [self._row_to_candle(row) for row in rows]
    
    def get_range(
        self,
        symbol: str,
        timeframe: str,
        start_time: datetime,
        end_time: datetime,
    ) -> List[Candle]:
        """
        Get candles within a time range.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            start_time: Start of range (inclusive)
            end_time: End of range (inclusive)
            
        Returns:
            List of candles, oldest first
        """
        query = """
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume
            FROM candles
            WHERE symbol = %s 
              AND timeframe = %s
              AND timestamp >= %s
              AND timestamp <= %s
            ORDER BY timestamp ASC
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe, start_time, end_time))
        return [self._row_to_candle(row) for row in rows]
    
    def get_count(self, symbol: str, timeframe: str) -> int:
        """
        Get total candle count.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            
        Returns:
            Total number of candles
        """
        query = """
            SELECT COUNT(*) as count
            FROM candles
            WHERE symbol = %s AND timeframe = %s
        """
        
        result = self.db.fetch_one(query, (symbol, timeframe))
        return result["count"] if result else 0
    
    def check_missing(
        self,
        symbol: str,
        timeframe: str,
        start_time: datetime,
        end_time: datetime,
    ) -> List[datetime]:
        """
        Check for missing candles in a range.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            start_time: Start of range
            end_time: End of range
            
        Returns:
            List of missing candle timestamps
        """
        from src.utils.time_utils import parse_timeframe_minutes
        from datetime import timedelta
        
        # Get all timestamps in range
        query = """
            SELECT timestamp
            FROM candles
            WHERE symbol = %s 
              AND timeframe = %s
              AND timestamp >= %s
              AND timestamp <= %s
            ORDER BY timestamp ASC
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe, start_time, end_time))
        existing = {row["timestamp"] for row in rows}
        
        # Generate expected timestamps
        minutes = parse_timeframe_minutes(timeframe)
        delta = timedelta(minutes=minutes)
        
        missing = []
        current = start_time
        while current <= end_time:
            if current not in existing:
                missing.append(current)
            current += delta
        
        return missing
    
    def check_duplicates(self, symbol: str, timeframe: str) -> List[datetime]:
        """
        Check for duplicate candles (should not exist due to UNIQUE constraint).
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            
        Returns:
            List of duplicate timestamps (empty if none)
        """
        query = """
            SELECT timestamp, COUNT(*) as cnt
            FROM candles
            WHERE symbol = %s AND timeframe = %s
            GROUP BY timestamp
            HAVING COUNT(*) > 1
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe))
        return [row["timestamp"] for row in rows]
    
    def _row_to_candle(self, row: dict) -> Candle:
        """Convert database row to Candle object."""
        return Candle(
            symbol=row["symbol"],
            timeframe=row["timeframe"],
            timestamp=row["timestamp"],
            open=Decimal(str(row["open"])),
            high=Decimal(str(row["high"])),
            low=Decimal(str(row["low"])),
            close=Decimal(str(row["close"])),
            volume=Decimal(str(row["volume"])),
        )
