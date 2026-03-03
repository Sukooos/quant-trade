"""
Momentum/Breakout Strategy

Module 2: Donchian Channel Breakout with Volume Confirmation.
Complements Module 1 (Mean Reversion) for portfolio approach.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Tuple

from src.models.candle import Candle
from src.models.signal import Bias
from src.engines.signal_engine import calculate_ema, calculate_atr
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class MomentumConfig:
    """Momentum strategy configuration."""
    # Donchian Channel
    donchian_period: int = 20
    
    # Trend filter
    ema_fast: int = 50
    ema_slow: int = 200
    
    # Volume filter
    volume_lookback: int = 20
    volume_threshold: float = 1.5  # 1.5x average
    
    # SL/TP
    atr_period: int = 14
    sl_multiplier: float = 2.0  # Wider than mean reversion
    tp_multiplier: float = 3.0  # R:R = 1.5
    
    # Trade limiters
    cooldown_candles: int = 2
    max_trades_per_day: int = 3


def calculate_donchian(
    candles: List[Candle],
    period: int = 20,
) -> Optional[Tuple[Decimal, Decimal, Decimal]]:
    """
    Calculate Donchian Channel.
    
    Returns:
        Tuple of (upper, lower, middle) or None
    """
    if len(candles) < period:
        return None
    
    recent = candles[-period:]
    
    upper = max(c.high for c in recent)
    lower = min(c.low for c in recent)
    middle = (upper + lower) / 2
    
    return upper, lower, middle


def calculate_volume_ratio(
    candles: List[Candle],
    lookback: int = 20,
) -> Optional[float]:
    """
    Calculate current volume vs average.
    
    Returns:
        Ratio (e.g., 1.5 = 50% above average)
    """
    if len(candles) < lookback + 1:
        return None
    
    avg_volume = sum(c.volume for c in candles[-(lookback+1):-1]) / lookback
    current_volume = candles[-1].volume
    
    if avg_volume == 0:
        return None
    
    return float(current_volume / avg_volume)


class MomentumStrategy:
    """
    Donchian Channel Breakout Strategy.
    
    Entry:
    - LONG: Close > Donchian Upper + EMA trend + Volume spike
    - SHORT: Close < Donchian Lower + EMA trend + Volume spike
    """
    
    def __init__(self, config: MomentumConfig = None):
        self.config = config or MomentumConfig()
    
    def generate_signal(
        self,
        candles: List[Candle],
    ) -> Optional[dict]:
        """
        Generate breakout signal.
        
        Returns:
            Signal dict or None
        """
        min_history = max(
            self.config.donchian_period,
            self.config.ema_slow,
            self.config.volume_lookback,
        ) + 10
        
        if len(candles) < min_history:
            return None
        
        current = candles[-1]
        closes = [c.close for c in candles]
        
        # 1. Calculate Donchian Channel (excluding current candle)
        donchian = calculate_donchian(candles[:-1], self.config.donchian_period)
        if donchian is None:
            return None
        
        upper, lower, middle = donchian
        
        # 2. Check EMA trend
        ema_fast = calculate_ema(closes, self.config.ema_fast)
        ema_slow = calculate_ema(closes, self.config.ema_slow)
        
        if ema_fast is None or ema_slow is None:
            return None
        
        trend = "UP" if ema_fast > ema_slow else "DOWN"
        
        # 3. Check volume
        volume_ratio = calculate_volume_ratio(candles, self.config.volume_lookback)
        if volume_ratio is None:
            return None
        
        has_volume = volume_ratio >= self.config.volume_threshold
        
        # 4. Check breakout
        is_breakout_long = current.close > upper
        is_breakout_short = current.close < lower
        
        # 5. Generate signal
        signal = None
        
        if is_breakout_long and trend == "UP" and has_volume:
            signal = {
                "side": "LONG",
                "bias": Bias.LONG,
                "breakout_level": upper,
                "volume_ratio": volume_ratio,
                "ema_fast": ema_fast,
                "ema_slow": ema_slow,
            }
        elif is_breakout_short and trend == "DOWN" and has_volume:
            signal = {
                "side": "SHORT",
                "bias": Bias.SHORT,
                "breakout_level": lower,
                "volume_ratio": volume_ratio,
                "ema_fast": ema_fast,
                "ema_slow": ema_slow,
            }
        
        if signal:
            # Add ATR for SL/TP
            atr = calculate_atr(candles, self.config.atr_period)
            if atr:
                signal["atr"] = atr
            else:
                return None
        
        return signal
    
    def calculate_sl_tp(
        self,
        entry_price: Decimal,
        side: str,
        atr: Decimal,
    ) -> Tuple[Decimal, Decimal]:
        """Calculate SL and TP prices."""
        sl_distance = atr * Decimal(str(self.config.sl_multiplier))
        tp_distance = atr * Decimal(str(self.config.tp_multiplier))
        
        if side == "LONG":
            sl = entry_price - sl_distance
            tp = entry_price + tp_distance
        else:
            sl = entry_price + sl_distance
            tp = entry_price - tp_distance
        
        return sl, tp
