"""Tests for candle validation."""

import pytest
from datetime import datetime, timezone
from decimal import Decimal

from src.models.candle import Candle, is_valid_candle, CandleValidationError, validate_candle_or_raise


class TestCandleValidation:
    """Test suite for candle validation rules."""
    
    def test_valid_candle(self):
        """Test that a valid candle passes validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is True
        assert error is None
    
    def test_high_less_than_low_fails(self):
        """Test that high < low fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("49000.00"),  # Invalid: lower than low
            low=Decimal("51000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "high" in error and "low" in error
    
    def test_high_less_than_open_fails(self):
        """Test that high < open fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("52000.00"),  # Invalid: higher than high
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "high" in error and "open" in error
    
    def test_high_less_than_close_fails(self):
        """Test that high < close fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("52000.00"),  # Invalid: higher than high
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "high" in error and "close" in error
    
    def test_low_greater_than_open_fails(self):
        """Test that low > open fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("48000.00"),  # Invalid: lower than low
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "low" in error and "open" in error
    
    def test_low_greater_than_close_fails(self):
        """Test that low > close fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("48000.00"),  # Invalid: lower than low
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "low" in error and "close" in error
    
    def test_negative_volume_fails(self):
        """Test that negative volume fails validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("-100.00"),  # Invalid: negative
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is False
        assert "volume" in error and "negative" in error
    
    def test_zero_volume_passes(self):
        """Test that zero volume passes validation (some markets have zero volume periods)."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("0"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is True
    
    def test_doji_candle_passes(self):
        """Test that doji candle (open == close) passes validation."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50000.00"),  # Same as open
            volume=Decimal("1000.00"),
        )
        
        is_valid, error = is_valid_candle(candle)
        assert is_valid is True
    
    def test_validate_or_raise(self):
        """Test that validate_candle_or_raise raises exception for invalid candle."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("49000.00"),  # Invalid
            low=Decimal("51000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        with pytest.raises(CandleValidationError):
            validate_candle_or_raise(candle)
    
    def test_timestamp_utc_conversion(self):
        """Test that naive timestamp is converted to UTC."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0),  # No timezone
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        assert candle.timestamp.tzinfo is not None
        is_valid, error = is_valid_candle(candle)
        assert is_valid is True


class TestCandleImmutability:
    """Test that candles are immutable."""
    
    def test_candle_is_frozen(self):
        """Test that candle attributes cannot be modified."""
        candle = Candle(
            symbol="BTCUSDT",
            timeframe="1h",
            timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            open=Decimal("50000.00"),
            high=Decimal("51000.00"),
            low=Decimal("49000.00"),
            close=Decimal("50500.00"),
            volume=Decimal("1000.00"),
        )
        
        with pytest.raises(AttributeError):
            candle.close = Decimal("52000.00")
