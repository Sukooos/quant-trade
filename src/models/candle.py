"""
Candle Model

OHLCV data representation with strict validation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional


class CandleValidationError(Exception):
    """Raised when candle validation fails."""
    pass


@dataclass(frozen=True)
class Candle:
    """
    Immutable OHLCV candle representation.
    
    All prices use Decimal for precision.
    Timestamp is always UTC, representing candle OPEN time.
    """
    symbol: str
    timeframe: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self):
        """Validate on creation."""
        # Ensure timestamp is UTC
        if self.timestamp.tzinfo is None:
            object.__setattr__(
                self, 
                'timestamp', 
                self.timestamp.replace(tzinfo=timezone.utc)
            )


def is_valid_candle(candle: Candle) -> tuple[bool, Optional[str]]:
    """
    Validate candle data integrity.
    
    Returns:
        Tuple of (is_valid, error_message)
        If valid: (True, None)
        If invalid: (False, "reason")
    
    Validation Rules:
    - All fields must be present (enforced by dataclass)
    - high >= low
    - high >= open AND high >= close
    - low <= open AND low <= close
    - volume >= 0
    - timestamp must be UTC
    """
    
    # Check high >= low
    if candle.high < candle.low:
        return False, f"high ({candle.high}) < low ({candle.low})"
    
    # Check high is highest
    if candle.high < candle.open:
        return False, f"high ({candle.high}) < open ({candle.open})"
    if candle.high < candle.close:
        return False, f"high ({candle.high}) < close ({candle.close})"
    
    # Check low is lowest
    if candle.low > candle.open:
        return False, f"low ({candle.low}) > open ({candle.open})"
    if candle.low > candle.close:
        return False, f"low ({candle.low}) > close ({candle.close})"
    
    # Check volume non-negative
    if candle.volume < 0:
        return False, f"volume ({candle.volume}) is negative"
    
    # Check timestamp has timezone
    if candle.timestamp.tzinfo is None:
        return False, "timestamp has no timezone info"
    
    return True, None


def validate_candle_or_raise(candle: Candle) -> None:
    """
    Validate candle and raise exception if invalid.
    
    Raises:
        CandleValidationError: If validation fails
    """
    is_valid, error = is_valid_candle(candle)
    if not is_valid:
        raise CandleValidationError(f"Invalid candle: {error}")


def is_candle_closed(candle: Candle, current_time: datetime) -> bool:
    """
    Check if candle is closed (not partial).
    
    Args:
        candle: The candle to check
        current_time: Current UTC time
        
    Returns:
        True if candle is closed, False if still forming
    """
    from src.utils.time_utils import get_candle_close_time
    
    close_time = get_candle_close_time(candle.timestamp, candle.timeframe)
    return current_time >= close_time
