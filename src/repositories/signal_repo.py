"""
Signal Repository

Raw SQL operations for signal data.
Signals are APPEND-ONLY and IMMUTABLE.
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from src.db import get_database
from src.models.signal import Signal, Bias
from src.utils.logger import get_logger


logger = get_logger(__name__)


class SignalRepository:
    """
    Repository for signal data operations.
    
    IMPORTANT: Signals are immutable.
    - No UPDATE operations allowed
    - Only INSERT (append)
    - Database has trigger to prevent updates
    """
    
    def __init__(self):
        self.db = get_database()
    
    def save(self, signal: Signal) -> Signal:
        """
        Save a new signal.
        
        Args:
            signal: Signal to save
            
        Returns:
            Saved signal with ID
        """
        query = """
            INSERT INTO signals (symbol, timeframe, bias, z_score, atr, timestamp)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, created_at
        """
        
        result = self.db.insert_returning(query, (
            signal.symbol,
            signal.timeframe,
            signal.bias.value,
            signal.z_score,
            signal.atr,
            signal.timestamp,
        ))
        
        # Return signal with database ID
        return Signal(
            id=result["id"],
            symbol=signal.symbol,
            timeframe=signal.timeframe,
            bias=signal.bias,
            z_score=signal.z_score,
            atr=signal.atr,
            timestamp=signal.timestamp,
            created_at=result["created_at"],
        )
    
    def get_latest(
        self,
        symbol: str,
        timeframe: str,
    ) -> Optional[Signal]:
        """
        Get the most recent signal.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Signal timeframe
            
        Returns:
            Latest signal, or None if no signals exist
        """
        query = """
            SELECT id, symbol, timeframe, bias, z_score, atr, timestamp, created_at
            FROM signals
            WHERE symbol = %s AND timeframe = %s
            ORDER BY timestamp DESC
            LIMIT 1
        """
        
        row = self.db.fetch_one(query, (symbol, timeframe))
        return self._row_to_signal(row) if row else None
    
    def get_by_id(self, signal_id: int) -> Optional[Signal]:
        """
        Get signal by ID.
        
        Args:
            signal_id: Signal database ID
            
        Returns:
            Signal, or None if not found
        """
        query = """
            SELECT id, symbol, timeframe, bias, z_score, atr, timestamp, created_at
            FROM signals
            WHERE id = %s
        """
        
        row = self.db.fetch_one(query, (signal_id,))
        return self._row_to_signal(row) if row else None
    
    def get_range(
        self,
        symbol: str,
        timeframe: str,
        start_time: datetime,
        end_time: datetime,
    ) -> List[Signal]:
        """
        Get signals within a time range.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Signal timeframe
            start_time: Start of range (inclusive)
            end_time: End of range (inclusive)
            
        Returns:
            List of signals, oldest first
        """
        query = """
            SELECT id, symbol, timeframe, bias, z_score, atr, timestamp, created_at
            FROM signals
            WHERE symbol = %s 
              AND timeframe = %s
              AND timestamp >= %s
              AND timestamp <= %s
            ORDER BY timestamp ASC
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe, start_time, end_time))
        return [self._row_to_signal(row) for row in rows]
    
    def get_all(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 1000,
    ) -> List[Signal]:
        """
        Get all signals for analysis.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Signal timeframe
            limit: Maximum number of signals
            
        Returns:
            List of signals, newest first
        """
        query = """
            SELECT id, symbol, timeframe, bias, z_score, atr, timestamp, created_at
            FROM signals
            WHERE symbol = %s AND timeframe = %s
            ORDER BY timestamp DESC
            LIMIT %s
        """
        
        rows = self.db.fetch_all(query, (symbol, timeframe, limit))
        return [self._row_to_signal(row) for row in rows]
    
    def count(self, symbol: str, timeframe: str) -> int:
        """
        Get total signal count.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Signal timeframe
            
        Returns:
            Total number of signals
        """
        query = """
            SELECT COUNT(*) as count
            FROM signals
            WHERE symbol = %s AND timeframe = %s
        """
        
        result = self.db.fetch_one(query, (symbol, timeframe))
        return result["count"] if result else 0
    
    def _row_to_signal(self, row: dict) -> Signal:
        """Convert database row to Signal object."""
        return Signal(
            id=row["id"],
            symbol=row["symbol"],
            timeframe=row["timeframe"],
            bias=Bias(row["bias"]),
            z_score=float(row["z_score"]),
            atr=Decimal(str(row["atr"])),
            timestamp=row["timestamp"],
            created_at=row["created_at"],
        )
