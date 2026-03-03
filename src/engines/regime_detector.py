"""
Market Regime Detection

Detect market regime: TRENDING vs RANGING
Mean reversion works in ranging markets, momentum works in trending.
"""

from decimal import Decimal
from typing import List, Optional, Tuple
from enum import Enum
from dataclasses import dataclass

from src.models.candle import Candle
from src.engines.signal_engine import calculate_atr, calculate_ema
from src.utils.logger import get_logger


logger = get_logger(__name__)


class MarketRegime(Enum):
    """Market regime types."""
    TRENDING = "TRENDING"
    RANGING = "RANGING"
    VOLATILE = "VOLATILE"  # High volatility - dangerous
    UNKNOWN = "UNKNOWN"


@dataclass
class RegimeMetrics:
    """Metrics used for regime detection."""
    atr: Decimal
    atr_percent: float  # ATR as % of price
    atr_sma: Decimal  # SMA of ATR (volatility baseline)
    adr: float  # Average Daily Range %
    ema_distance: float  # Distance between fast/slow EMA
    choppiness: float  # Choppiness Index (0-100)
    regime: MarketRegime


def calculate_choppiness_index(
    candles: List[Candle],
    period: int = 14,
) -> Optional[float]:
    """
    Calculate Choppiness Index.
    
    CI = 100 * LOG10(SUM(ATR, period) / (Highest High - Lowest Low)) / LOG10(period)
    
    Interpretation:
    - CI > 61.8 = RANGING (choppy)
    - CI < 38.2 = TRENDING (directional)
    - 38.2 - 61.8 = Transitional
    
    Returns value 0-100.
    """
    import math
    
    if len(candles) < period + 1:
        return None
    
    recent = candles[-period:]
    
    # Calculate True Range for each candle
    tr_sum = Decimal("0")
    for i, candle in enumerate(recent):
        if i == 0:
            tr = candle.high - candle.low
        else:
            prev_close = recent[i-1].close
            high_low = candle.high - candle.low
            high_prev = abs(candle.high - prev_close)
            low_prev = abs(candle.low - prev_close)
            tr = max(high_low, high_prev, low_prev)
        tr_sum += tr
    
    # Highest high and lowest low in period
    highest = max(c.high for c in recent)
    lowest = min(c.low for c in recent)
    
    range_hl = highest - lowest
    
    if range_hl == 0:
        return 50.0  # Neutral
    
    try:
        ci = 100 * math.log10(float(tr_sum / range_hl)) / math.log10(period)
        return max(0, min(100, ci))  # Clamp to 0-100
    except (ValueError, ZeroDivisionError):
        return None


def calculate_atr_percent(
    candles: List[Candle],
    period: int = 14,
) -> Optional[float]:
    """
    Calculate ATR as percentage of price.
    
    High ATR% = volatile market
    Low ATR% = calm market
    """
    atr = calculate_atr(candles, period)
    if atr is None:
        return None
    
    current_price = candles[-1].close
    if current_price == 0:
        return None
    
    return float(atr / current_price) * 100


def is_ranging_market(
    candles: List[Candle],
    choppiness_threshold: float = 55.0,  # > this = ranging
    atr_percentile_max: float = 70.0,  # ATR not too high
) -> Tuple[bool, RegimeMetrics]:
    """
    Check if market is in ranging (sideways) regime.
    
    Uses Choppiness Index as primary indicator.
    
    Returns:
        Tuple of (is_ranging, metrics)
    """
    if len(candles) < 50:
        return False, None
    
    # Calculate Choppiness Index
    choppiness = calculate_choppiness_index(candles, 14)
    if choppiness is None:
        return False, None
    
    # Calculate ATR
    atr = calculate_atr(candles, 14)
    atr_percent = calculate_atr_percent(candles, 14)
    
    if atr is None or atr_percent is None:
        return False, None
    
    # Calculate EMA distance (simple, no loop)
    closes = [c.close for c in candles]
    ema_fast = calculate_ema(closes, 20)
    ema_slow = calculate_ema(closes, 50)
    
    if ema_fast and ema_slow and ema_slow > 0:
        ema_distance = abs(float(ema_fast - ema_slow) / float(ema_slow)) * 100
    else:
        ema_distance = 0.0
    
    # Determine regime based on Choppiness Index
    # CI > 61.8 = Definitely ranging
    # CI > 50 = Likely ranging
    # CI < 38.2 = Trending
    
    if atr_percent > 8.0:
        regime = MarketRegime.VOLATILE
    elif choppiness >= 61.8:
        regime = MarketRegime.RANGING
    elif choppiness >= choppiness_threshold:
        regime = MarketRegime.RANGING
    elif choppiness < 38.2:
        regime = MarketRegime.TRENDING
    else:
        regime = MarketRegime.UNKNOWN
    
    metrics = RegimeMetrics(
        atr=atr,
        atr_percent=atr_percent,
        atr_sma=atr,  # Simplified - just use current ATR
        adr=0.0,  # Skipped for performance
        ema_distance=ema_distance,
        choppiness=choppiness,
        regime=regime,
    )
    
    return regime == MarketRegime.RANGING, metrics


def get_regime(candles: List[Candle]) -> Tuple[MarketRegime, Optional[RegimeMetrics]]:
    """
    Get current market regime.
    
    Returns:
        Tuple of (regime, metrics)
    """
    is_ranging, metrics = is_ranging_market(candles)
    
    if metrics is None:
        return MarketRegime.UNKNOWN, None
    
    return metrics.regime, metrics
