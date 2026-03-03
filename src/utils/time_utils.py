"""
Time Utilities

Timezone-aware time operations for candle and trading logic.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict


# Timeframe to minutes mapping
TIMEFRAME_MINUTES: Dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "6h": 360,
    "8h": 480,
    "12h": 720,
    "1d": 1440,
    "3d": 4320,
    "1w": 10080,
}


def parse_timeframe_minutes(timeframe: str) -> int:
    """
    Convert timeframe string to minutes.
    
    Args:
        timeframe: Timeframe string (e.g., "1h", "4h", "1d")
        
    Returns:
        Number of minutes in the timeframe
        
    Raises:
        ValueError: If timeframe is not recognized
    """
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unknown timeframe: {timeframe}")
    return TIMEFRAME_MINUTES[timeframe]


def get_candle_close_time(open_time: datetime, timeframe: str) -> datetime:
    """
    Calculate candle close time from open time.
    
    Args:
        open_time: Candle open timestamp (UTC)
        timeframe: Timeframe string (e.g., "1h", "4h")
        
    Returns:
        Candle close timestamp (UTC)
    """
    minutes = parse_timeframe_minutes(timeframe)
    return open_time + timedelta(minutes=minutes)


def is_candle_time_aligned(timestamp: datetime, timeframe: str) -> bool:
    """
    Check if timestamp is properly aligned to timeframe.
    
    For example, 4h candles should start at 00:00, 04:00, 08:00, etc.
    
    Args:
        timestamp: Timestamp to check
        timeframe: Timeframe string
        
    Returns:
        True if timestamp is aligned to timeframe
    """
    minutes = parse_timeframe_minutes(timeframe)
    
    # Convert to total minutes from midnight
    total_minutes = timestamp.hour * 60 + timestamp.minute
    
    # Check if aligned
    return total_minutes % minutes == 0 and timestamp.second == 0 and timestamp.microsecond == 0


def get_current_candle_open(timeframe: str, current_time: datetime = None) -> datetime:
    """
    Get the open time of the current forming candle.
    
    Args:
        timeframe: Timeframe string
        current_time: Current time (defaults to now UTC)
        
    Returns:
        Open timestamp of current candle
    """
    if current_time is None:
        current_time = datetime.now(timezone.utc)
    
    minutes = parse_timeframe_minutes(timeframe)
    
    # Calculate minutes from midnight
    total_minutes = current_time.hour * 60 + current_time.minute
    
    # Find aligned candle open
    aligned_minutes = (total_minutes // minutes) * minutes
    
    return current_time.replace(
        hour=aligned_minutes // 60,
        minute=aligned_minutes % 60,
        second=0,
        microsecond=0,
    )


def get_last_closed_candle_time(timeframe: str, current_time: datetime = None) -> datetime:
    """
    Get the open time of the last closed candle.
    
    Args:
        timeframe: Timeframe string
        current_time: Current time (defaults to now UTC)
        
    Returns:
        Open timestamp of last closed candle
    """
    current_candle = get_current_candle_open(timeframe, current_time)
    minutes = parse_timeframe_minutes(timeframe)
    return current_candle - timedelta(minutes=minutes)


def utc_now() -> datetime:
    """Get current UTC time."""
    return datetime.now(timezone.utc)
