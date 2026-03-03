"""
Signal Engine

Core signal generation logic.
HTF Filter (4H) + LTF Mean Reversion (15M)
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional, Tuple
import numpy as np

from src.models.candle import Candle
from src.models.signal import Signal, Bias
from src.utils.logger import get_logger, get_trade_logger


logger = get_logger(__name__)
trade_logger = get_trade_logger()


# ============================================
# CONFIGURATION (from SIGNAL_LOGIC.md)
# ============================================

@dataclass(frozen=True)
class HTFConfig:
    """HTF Filter Configuration."""
    timeframe: str = "4h"
    ema_fast_period: int = 50
    ema_slow_period: int = 200
    min_distance_pct: float = 0.1  # Minimum EMA separation %


@dataclass(frozen=True)
class LTFConfig:
    """LTF Mean Reversion Configuration."""
    timeframe: str = "15m"
    lookback: int = 20
    ema_period: int = 20
    z_score_long_threshold: float = -1.5
    z_score_short_threshold: float = 1.5
    z_score_exit_threshold: float = 0.0


@dataclass(frozen=True)
class RiskConfig:
    """Risk Configuration for SL/TP."""
    atr_period: int = 14
    sl_multiplier: float = 1.5
    tp_multiplier: float = 2.0


# ============================================
# INDICATOR CALCULATIONS
# ============================================

def calculate_ema(prices: List[Decimal], period: int) -> Optional[Decimal]:
    """
    Calculate Exponential Moving Average.
    
    Args:
        prices: List of prices (oldest first)
        period: EMA period
        
    Returns:
        EMA value, or None if insufficient data
    """
    if len(prices) < period:
        return None
    
    # Convert to numpy for calculation
    prices_np = np.array([float(p) for p in prices], dtype=np.float64)
    
    # Calculate EMA
    multiplier = 2 / (period + 1)
    ema = prices_np[0]
    
    for price in prices_np[1:]:
        ema = (price * multiplier) + (ema * (1 - multiplier))
    
    return Decimal(str(round(ema, 8)))


def calculate_sma(prices: List[Decimal], period: int) -> Optional[Decimal]:
    """
    Calculate Simple Moving Average.
    
    Args:
        prices: List of prices (oldest first)
        period: SMA period
        
    Returns:
        SMA value, or None if insufficient data
    """
    if len(prices) < period:
        return None
    
    recent = prices[-period:]
    return sum(recent) / period


def calculate_atr(candles: List[Candle], period: int = 14) -> Optional[Decimal]:
    """
    Calculate Average True Range.
    
    Args:
        candles: List of candles (oldest first)
        period: ATR period
        
    Returns:
        ATR value, or None if insufficient data
    """
    if len(candles) < period + 1:
        return None
    
    true_ranges = []
    
    for i in range(1, len(candles)):
        high = float(candles[i].high)
        low = float(candles[i].low)
        prev_close = float(candles[i - 1].close)
        
        tr = max(
            high - low,
            abs(high - prev_close),
            abs(low - prev_close)
        )
        true_ranges.append(tr)
    
    # Use recent period for ATR
    recent_tr = true_ranges[-period:]
    atr = sum(recent_tr) / len(recent_tr)
    
    return Decimal(str(round(atr, 8)))


def calculate_z_score(
    prices: List[Decimal],
    current_price: Decimal,
    lookback: int,
) -> Optional[float]:
    """
    Calculate Z-Score for mean reversion.
    
    Z = (current - mean) / std
    
    Args:
        prices: List of prices (oldest first)
        current_price: Current price
        lookback: Lookback period
        
    Returns:
        Z-score, or None if insufficient data
    """
    if len(prices) < lookback:
        return None
    
    # Get recent prices
    recent = [float(p) for p in prices[-lookback:]]
    
    mean = np.mean(recent)
    std = np.std(recent)
    
    if std == 0:
        return 0.0  # Flat market, no deviation
    
    z = (float(current_price) - mean) / std
    return round(z, 4)


# ============================================
# HTF FILTER
# ============================================

@dataclass
class HTFResult:
    """Result from HTF Filter analysis."""
    bias: Bias
    ema_fast: Decimal
    ema_slow: Decimal
    distance_pct: float
    timestamp: datetime


def analyze_htf(
    candles: List[Candle],
    config: HTFConfig = HTFConfig(),
) -> Optional[HTFResult]:
    """
    Analyze HTF to determine market bias.
    
    Rules:
    - LONG: EMA50 > EMA200 AND distance >= 0.1%
    - SHORT: EMA50 < EMA200 AND distance >= 0.1%
    - FLAT: distance < 0.1%
    
    Args:
        candles: List of 4H candles (oldest first)
        config: HTF configuration
        
    Returns:
        HTFResult with bias, or None if insufficient data
    """
    if len(candles) < config.ema_slow_period:
        logger.warning(
            f"Insufficient HTF data: {len(candles)} candles, "
            f"need {config.ema_slow_period}"
        )
        return None
    
    # Extract close prices
    closes = [c.close for c in candles]
    
    # Calculate EMAs
    ema_fast = calculate_ema(closes, config.ema_fast_period)
    ema_slow = calculate_ema(closes, config.ema_slow_period)
    
    if ema_fast is None or ema_slow is None:
        return None
    
    # Calculate distance percentage
    distance_pct = abs(float(ema_fast - ema_slow) / float(ema_slow)) * 100
    
    # Determine bias
    if distance_pct < config.min_distance_pct:
        bias = Bias.FLAT
    elif ema_fast > ema_slow:
        bias = Bias.LONG
    else:
        bias = Bias.SHORT
    
    return HTFResult(
        bias=bias,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
        distance_pct=distance_pct,
        timestamp=candles[-1].timestamp,
    )


# ============================================
# LTF MEAN REVERSION
# ============================================

@dataclass
class LTFResult:
    """Result from LTF Mean Reversion analysis."""
    z_score: float
    ema: Decimal
    current_close: Decimal
    entry_signal: Optional[Bias]  # LONG, SHORT, or None
    timestamp: datetime


def analyze_ltf(
    candles: List[Candle],
    htf_bias: Bias,
    config: LTFConfig = LTFConfig(),
) -> Optional[LTFResult]:
    """
    Analyze LTF for entry signals.
    
    Entry Rules:
    - LONG: z_score <= -1.5 AND Close < EMA20 AND htf_bias == LONG
    - SHORT: z_score >= +1.5 AND Close > EMA20 AND htf_bias == SHORT
    
    Args:
        candles: List of 15M candles (oldest first)
        htf_bias: Current HTF bias (LONG, SHORT, FLAT)
        config: LTF configuration
        
    Returns:
        LTFResult with entry signal, or None if insufficient data
    """
    if len(candles) < config.lookback:
        logger.warning(
            f"Insufficient LTF data: {len(candles)} candles, "
            f"need {config.lookback}"
        )
        return None
    
    # Extract close prices
    closes = [c.close for c in candles]
    current_close = candles[-1].close
    
    # Calculate indicators
    z_score = calculate_z_score(closes, current_close, config.lookback)
    ema = calculate_ema(closes, config.ema_period)
    
    if z_score is None or ema is None:
        return None
    
    # Determine entry signal
    entry_signal = None
    
    if htf_bias == Bias.FLAT:
        # No entry when HTF is flat
        entry_signal = None
        
    elif htf_bias == Bias.LONG:
        # LONG entry: z <= -1.5 AND Close < EMA20
        if z_score <= config.z_score_long_threshold and current_close < ema:
            entry_signal = Bias.LONG
            
    elif htf_bias == Bias.SHORT:
        # SHORT entry: z >= +1.5 AND Close > EMA20
        if z_score >= config.z_score_short_threshold and current_close > ema:
            entry_signal = Bias.SHORT
    
    return LTFResult(
        z_score=z_score,
        ema=ema,
        current_close=current_close,
        entry_signal=entry_signal,
        timestamp=candles[-1].timestamp,
    )


def check_exit_signal(
    z_score: float,
    config: LTFConfig = LTFConfig(),
) -> bool:
    """
    Check if z-score indicates exit (mean reversion complete).
    
    Args:
        z_score: Current z-score
        config: LTF configuration
        
    Returns:
        True if should exit (z-score near 0)
    """
    # Exit when z-score returns to approximately 0
    # Using a small threshold for "near zero"
    return abs(z_score) <= 0.3


# ============================================
# SIGNAL ENGINE
# ============================================

class SignalEngine:
    """
    Main signal generation engine.
    
    Combines HTF Filter and LTF Mean Reversion.
    """
    
    def __init__(
        self,
        htf_config: HTFConfig = HTFConfig(),
        ltf_config: LTFConfig = LTFConfig(),
        risk_config: RiskConfig = RiskConfig(),
    ):
        self.htf_config = htf_config
        self.ltf_config = ltf_config
        self.risk_config = risk_config
        
        # Track last entry to prevent re-entry on same candle
        self._last_entry_timestamp: Optional[datetime] = None
    
    def generate_signal(
        self,
        htf_candles: List[Candle],
        ltf_candles: List[Candle],
        has_open_position: bool = False,
    ) -> Optional[Signal]:
        """
        Generate trading signal.
        
        Args:
            htf_candles: 4H candles (oldest first)
            ltf_candles: 15M candles (oldest first)
            has_open_position: Whether there's an open position
            
        Returns:
            Signal if entry conditions met, None otherwise
        """
        # Rule: Max 1 position
        if has_open_position:
            logger.debug("Position already open, skipping signal generation")
            return None
        
        # Analyze HTF
        htf_result = analyze_htf(htf_candles, self.htf_config)
        
        if htf_result is None:
            logger.warning("HTF analysis failed - insufficient data")
            return None
        
        logger.debug(
            f"HTF: bias={htf_result.bias.value}, "
            f"EMA50={htf_result.ema_fast}, EMA200={htf_result.ema_slow}, "
            f"distance={htf_result.distance_pct:.3f}%"
        )
        
        # If HTF is FLAT, no trade
        if htf_result.bias == Bias.FLAT:
            trade_logger.log_skip("HTF bias is FLAT (trend unclear)")
            return None
        
        # Analyze LTF
        ltf_result = analyze_ltf(ltf_candles, htf_result.bias, self.ltf_config)
        
        if ltf_result is None:
            logger.warning("LTF analysis failed - insufficient data")
            return None
        
        logger.debug(
            f"LTF: z_score={ltf_result.z_score}, "
            f"EMA20={ltf_result.ema}, Close={ltf_result.current_close}, "
            f"entry_signal={ltf_result.entry_signal}"
        )
        
        # Check for entry signal
        if ltf_result.entry_signal is None:
            return None
        
        # Rule: No re-entry on same candle
        if (self._last_entry_timestamp is not None and 
            ltf_result.timestamp == self._last_entry_timestamp):
            trade_logger.log_skip("Re-entry on same candle blocked")
            return None
        
        # Calculate ATR for signal
        atr = calculate_atr(ltf_candles, self.risk_config.atr_period)
        
        if atr is None:
            logger.warning("ATR calculation failed - insufficient data")
            return None
        
        # Create signal
        signal = Signal(
            symbol=ltf_candles[-1].symbol,
            timeframe=self.ltf_config.timeframe,
            bias=ltf_result.entry_signal,
            z_score=ltf_result.z_score,
            atr=atr,
            timestamp=ltf_result.timestamp,
        )
        
        # Update last entry timestamp
        self._last_entry_timestamp = ltf_result.timestamp
        
        # Log signal
        trade_logger.log_signal(
            symbol=signal.symbol,
            timeframe=signal.timeframe,
            bias=signal.bias.value,
            z_score=signal.z_score,
            atr=float(signal.atr),
        )
        
        return signal
    
    def calculate_sl_tp(
        self,
        entry_price: Decimal,
        bias: Bias,
        atr: Decimal,
    ) -> Tuple[Decimal, Decimal]:
        """
        Calculate Stop Loss and Take Profit levels.
        
        Args:
            entry_price: Entry price
            bias: Trade direction (LONG or SHORT)
            atr: Current ATR value
            
        Returns:
            Tuple of (stop_loss, take_profit)
        """
        sl_distance = atr * Decimal(str(self.risk_config.sl_multiplier))
        tp_distance = atr * Decimal(str(self.risk_config.tp_multiplier))
        
        if bias == Bias.LONG:
            stop_loss = entry_price - sl_distance
            take_profit = entry_price + tp_distance
        else:  # SHORT
            stop_loss = entry_price + sl_distance
            take_profit = entry_price - tp_distance
        
        return stop_loss, take_profit
    
    def should_exit(
        self,
        ltf_candles: List[Candle],
    ) -> bool:
        """
        Check if position should be exited based on z-score.
        
        Args:
            ltf_candles: 15M candles (oldest first)
            
        Returns:
            True if z-score indicates exit
        """
        closes = [c.close for c in ltf_candles]
        current_close = ltf_candles[-1].close
        
        z_score = calculate_z_score(closes, current_close, self.ltf_config.lookback)
        
        if z_score is None:
            return False
        
        return check_exit_signal(z_score, self.ltf_config)
    
    def reset(self) -> None:
        """Reset engine state."""
        self._last_entry_timestamp = None
