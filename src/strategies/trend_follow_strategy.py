"""
Trend Following Strategy

Alternative to breakout - pure trend following.
Enter on pullback during trend, not on breakout.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Optional, Tuple

from src.models.candle import Candle
from src.models.signal import Bias
from src.engines.signal_engine import calculate_ema, calculate_atr
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class TrendFollowConfig:
    """Trend following configuration."""
    # Trend detection
    ema_fast: int = 20
    ema_slow: int = 50
    ema_trend: int = 200  # Main trend
    
    # Pullback entry
    pullback_ema: int = 10  # Touch this for entry
    
    # SL/TP
    atr_period: int = 14
    sl_multiplier: float = 1.5
    tp_multiplier: float = 2.5
    
    # Cooldown
    cooldown_candles: int = 3


def is_uptrend(
    candles: List[Candle],
    ema_fast: int = 20,
    ema_slow: int = 50,
    ema_trend: int = 200,
) -> Optional[bool]:
    """
    Check if in uptrend.
    
    Uptrend = EMA20 > EMA50 > EMA200
    """
    closes = [c.close for c in candles]
    
    fast = calculate_ema(closes, ema_fast)
    slow = calculate_ema(closes, ema_slow)
    trend = calculate_ema(closes, ema_trend)
    
    if not all([fast, slow, trend]):
        return None
    
    return fast > slow > trend


def is_downtrend(
    candles: List[Candle],
    ema_fast: int = 20,
    ema_slow: int = 50,
    ema_trend: int = 200,
) -> Optional[bool]:
    """Downtrend = EMA20 < EMA50 < EMA200"""
    closes = [c.close for c in candles]
    
    fast = calculate_ema(closes, ema_fast)
    slow = calculate_ema(closes, ema_slow)
    trend = calculate_ema(closes, ema_trend)
    
    if not all([fast, slow, trend]):
        return None
    
    return fast < slow < trend


class TrendFollowStrategy:
    """
    Trend Following with Pullback Entry.
    
    LONG:
    - Uptrend (EMA20 > EMA50 > EMA200)
    - Price pulls back to touch EMA10
    - Entry on next candle if trend still intact
    
    SHORT:
    - Downtrend (EMA20 < EMA50 < EMA200)
    - Price pulls up to touch EMA10
    - Entry on next candle if trend still intact
    """
    
    def __init__(self, config: TrendFollowConfig = None):
        self.config = config or TrendFollowConfig()
        self._last_pullback_idx = -999
    
    def generate_signal(
        self,
        candles: List[Candle],
        idx: int = 0,
    ) -> Optional[dict]:
        """Generate trend following signal."""
        min_history = self.config.ema_trend + 10
        
        if len(candles) < min_history:
            return None
        
        current = candles[-1]
        prev = candles[-2]
        closes = [c.close for c in candles]
        
        # Check trend
        uptrend = is_uptrend(
            candles,
            self.config.ema_fast,
            self.config.ema_slow,
            self.config.ema_trend,
        )
        
        downtrend = is_downtrend(
            candles,
            self.config.ema_fast,
            self.config.ema_slow,
            self.config.ema_trend,
        )
        
        if uptrend is None or downtrend is None:
            return None
        
        if not uptrend and not downtrend:
            return None  # No clear trend
        
        # Calculate pullback EMA
        pullback_ema = calculate_ema(closes, self.config.pullback_ema)
        if pullback_ema is None:
            return None
        
        signal = None
        
        if uptrend:
            # Check pullback: prev candle touched EMA10
            touched = prev.low <= pullback_ema <= prev.high
            # Current candle closing above EMA10
            resuming = current.close > pullback_ema
            
            if touched and resuming:
                signal = {
                    "side": "LONG",
                    "bias": Bias.LONG,
                    "pullback_ema": pullback_ema,
                }
        
        elif downtrend:
            touched = prev.low <= pullback_ema <= prev.high
            resuming = current.close < pullback_ema
            
            if touched and resuming:
                signal = {
                    "side": "SHORT",
                    "bias": Bias.SHORT,
                    "pullback_ema": pullback_ema,
                }
        
        if signal:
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
        """Calculate SL and TP."""
        sl_dist = atr * Decimal(str(self.config.sl_multiplier))
        tp_dist = atr * Decimal(str(self.config.tp_multiplier))
        
        if side == "LONG":
            sl = entry_price - sl_dist
            tp = entry_price + tp_dist
        else:
            sl = entry_price + sl_dist
            tp = entry_price - tp_dist
        
        return sl, tp
