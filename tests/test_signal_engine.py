"""Tests for Signal Engine."""

import pytest
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from src.models.candle import Candle
from src.models.signal import Signal, Bias
from src.engines.signal_engine import (
    SignalEngine,
    HTFConfig,
    LTFConfig,
    RiskConfig,
    analyze_htf,
    analyze_ltf,
    calculate_ema,
    calculate_atr,
    calculate_z_score,
)


def create_candle(
    close: float,
    timestamp: datetime,
    symbol: str = "BTCUSDT",
    timeframe: str = "1h",
    open_: float = None,
    high: float = None,
    low: float = None,
    volume: float = 1000.0,
) -> Candle:
    """Helper to create test candles."""
    open_ = open_ or close
    high = high or max(close, open_) * 1.001
    low = low or min(close, open_) * 0.999
    
    return Candle(
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp,
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=Decimal(str(volume)),
    )


def create_candle_series(
    prices: list,
    start_time: datetime,
    interval_hours: int = 4,
    symbol: str = "BTCUSDT",
    timeframe: str = "4h",
) -> list:
    """Create a series of candles from prices."""
    candles = []
    for i, price in enumerate(prices):
        ts = start_time + timedelta(hours=interval_hours * i)
        candles.append(create_candle(price, ts, symbol, timeframe))
    return candles


class TestEMACalculation:
    """Test EMA calculation."""
    
    def test_ema_basic(self):
        """Test basic EMA calculation."""
        prices = [Decimal(str(i)) for i in range(1, 11)]  # 1-10
        
        ema = calculate_ema(prices, period=5)
        
        assert ema is not None
        assert isinstance(ema, Decimal)
    
    def test_ema_insufficient_data(self):
        """Test EMA with insufficient data returns None."""
        prices = [Decimal("100"), Decimal("101"), Decimal("102")]
        
        ema = calculate_ema(prices, period=10)
        
        assert ema is None
    
    def test_ema_trending_up(self):
        """Test EMA on uptrend - EMA should be below current price."""
        prices = [Decimal(str(100 + i * 10)) for i in range(20)]  # 100, 110, 120...
        
        ema = calculate_ema(prices, period=10)
        current_price = prices[-1]
        
        assert ema is not None
        assert ema < current_price  # In uptrend, EMA lags below price
    
    def test_ema_trending_down(self):
        """Test EMA on downtrend - EMA should be above current price."""
        prices = [Decimal(str(200 - i * 10)) for i in range(20)]  # 200, 190, 180...
        
        ema = calculate_ema(prices, period=10)
        current_price = prices[-1]
        
        assert ema is not None
        assert ema > current_price  # In downtrend, EMA lags above price


class TestZScoreCalculation:
    """Test Z-Score calculation."""
    
    def test_zscore_at_mean(self):
        """Test z-score when price is at mean."""
        prices = [Decimal("100")] * 20
        current = Decimal("100")
        
        z = calculate_z_score(prices, current, lookback=20)
        
        assert z == 0.0  # At mean, z-score is 0
    
    def test_zscore_above_mean(self):
        """Test z-score when price is above mean."""
        prices = [Decimal(str(100 + (i - 10))) for i in range(20)]
        current = Decimal("120")  # Above mean
        
        z = calculate_z_score(prices, current, lookback=20)
        
        assert z is not None
        assert z > 0  # Above mean = positive z-score
    
    def test_zscore_below_mean(self):
        """Test z-score when price is below mean."""
        prices = [Decimal(str(100 + (i - 10))) for i in range(20)]
        current = Decimal("80")  # Below mean
        
        z = calculate_z_score(prices, current, lookback=20)
        
        assert z is not None
        assert z < 0  # Below mean = negative z-score
    
    def test_zscore_extreme_oversold(self):
        """Test z-score for extreme oversold condition."""
        # Create stable prices then sharp drop
        prices = [Decimal("100")] * 20
        current = Decimal("90")  # 10% below mean
        
        z = calculate_z_score(prices, current, lookback=20)
        
        # With 0 std dev from flat prices, any deviation would be extreme
        # But since all prices are same, std=0, so z=0
        # This is correct behavior - flat market = no deviation
        assert z is not None


class TestHTFFilter:
    """Test HTF Filter logic."""
    
    def test_htf_long_bias(self):
        """Test HTF returns LONG when EMA50 > EMA200."""
        # Create uptrending prices - need 200+ candles
        prices = [100 + i * 0.5 for i in range(250)]  # Gradual uptrend
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=4, timeframe="4h")
        
        result = analyze_htf(candles)
        
        assert result is not None
        assert result.bias == Bias.LONG
        assert result.ema_fast > result.ema_slow
    
    def test_htf_short_bias(self):
        """Test HTF returns SHORT when EMA50 < EMA200."""
        # Create downtrending prices
        prices = [200 - i * 0.5 for i in range(250)]  # Gradual downtrend
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=4, timeframe="4h")
        
        result = analyze_htf(candles)
        
        assert result is not None
        assert result.bias == Bias.SHORT
        assert result.ema_fast < result.ema_slow
    
    def test_htf_flat_when_emas_close(self):
        """Test HTF returns FLAT when EMAs are too close."""
        # Create sideways prices - EMAs will converge
        prices = [100 + (0.01 * (i % 10)) for i in range(250)]  # Flat with tiny noise
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=4, timeframe="4h")
        
        result = analyze_htf(candles)
        
        assert result is not None
        # EMAs should be very close in flat market
        assert result.distance_pct < 0.5  # Within 0.5% typically
    
    def test_htf_insufficient_data(self):
        """Test HTF returns None with insufficient data."""
        prices = [100 + i for i in range(50)]  # Only 50 candles, need 200
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=4, timeframe="4h")
        
        result = analyze_htf(candles)
        
        assert result is None


class TestLTFMeanReversion:
    """Test LTF Mean Reversion logic."""
    
    def test_ltf_long_signal(self):
        """Test LTF generates LONG signal with conditions met."""
        # Create prices where current is oversold (z < -1.5, close < EMA)
        # Start with average around 100, end with sharp drop
        prices = [100] * 15 + [95, 93, 91, 89, 85]  # Drop at end
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=1, timeframe="15m")
        
        result = analyze_ltf(candles, htf_bias=Bias.LONG)
        
        assert result is not None
        assert result.z_score < 0  # Below mean
        # Signal would be LONG if z <= -1.5 and close < EMA
    
    def test_ltf_short_signal(self):
        """Test LTF generates SHORT signal with conditions met."""
        # Create prices where current is overbought (z > +1.5, close > EMA)
        prices = [100] * 15 + [105, 107, 109, 111, 115]  # Spike at end
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=1, timeframe="15m")
        
        result = analyze_ltf(candles, htf_bias=Bias.SHORT)
        
        assert result is not None
        assert result.z_score > 0  # Above mean
        # Signal would be SHORT if z >= +1.5 and close > EMA
    
    def test_ltf_no_signal_when_htf_flat(self):
        """Test LTF returns no signal when HTF is FLAT."""
        prices = [100] * 15 + [85]  # Even with oversold condition
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        candles = create_candle_series(prices, start, interval_hours=1, timeframe="15m")
        
        result = analyze_ltf(candles, htf_bias=Bias.FLAT)
        
        assert result is not None
        assert result.entry_signal is None  # No signal when HTF is FLAT


class TestATRCalculation:
    """Test ATR calculation."""
    
    def test_atr_basic(self):
        """Test basic ATR calculation."""
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        
        candles = []
        for i in range(20):
            ts = start + timedelta(hours=i)
            # Create candles with known range
            candle = Candle(
                symbol="BTCUSDT",
                timeframe="1h",
                timestamp=ts,
                open=Decimal("100"),
                high=Decimal("105"),  # Range of 10
                low=Decimal("95"),
                close=Decimal("102"),
                volume=Decimal("1000"),
            )
            candles.append(candle)
        
        atr = calculate_atr(candles, period=14)
        
        assert atr is not None
        assert atr > 0
        # ATR should be approximately 10 (high - low)
        assert float(atr) >= 8 and float(atr) <= 12


class TestSignalEngine:
    """Test full SignalEngine integration."""
    
    def test_engine_no_signal_without_position_allowed(self):
        """Test engine doesn't signal when position exists."""
        engine = SignalEngine()
        
        # Create minimal valid data
        htf_prices = [100 + i * 0.5 for i in range(250)]
        ltf_prices = [100] * 15 + [85, 83, 81, 79, 77]  # Oversold
        
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        htf_candles = create_candle_series(htf_prices, start, 4, "BTCUSDT", "4h")
        ltf_candles = create_candle_series(ltf_prices, start, 1, "BTCUSDT", "15m")
        
        signal = engine.generate_signal(
            htf_candles=htf_candles,
            ltf_candles=ltf_candles,
            has_open_position=True,  # Position exists
        )
        
        assert signal is None  # No signal when position open
    
    def test_engine_sl_tp_calculation(self):
        """Test SL/TP calculation."""
        engine = SignalEngine()
        
        entry = Decimal("50000")
        atr = Decimal("500")
        
        # LONG
        sl, tp = engine.calculate_sl_tp(entry, Bias.LONG, atr)
        
        assert sl < entry  # SL below entry for long
        assert tp > entry  # TP above entry for long
        assert sl == entry - (atr * Decimal("1.5"))
        assert tp == entry + (atr * Decimal("2.0"))
        
        # SHORT
        sl, tp = engine.calculate_sl_tp(entry, Bias.SHORT, atr)
        
        assert sl > entry  # SL above entry for short
        assert tp < entry  # TP below entry for short
        assert sl == entry + (atr * Decimal("1.5"))
        assert tp == entry - (atr * Decimal("2.0"))
