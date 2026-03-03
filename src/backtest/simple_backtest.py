"""
Simplified Backtest Engine (Single Timeframe)

Uses only 4H data with HTF filter for faster testing.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import List, Optional, Tuple
import logging

from src.models.candle import Candle
from src.models.signal import Signal, Bias
from src.engines.signal_engine import (
    HTFConfig,
    RiskConfig,
    calculate_ema,
    calculate_atr,
    calculate_z_score,
)
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class SimpleBacktestConfig:
    """Simplified backtest configuration (single timeframe)."""
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")  # 0.5%
    
    # EMA parameters
    ema_fast: int = 50
    ema_slow: int = 200
    ema_distance_threshold: float = 0.1  # 0.1%
    
    # Mean reversion
    lookback: int = 20
    z_entry_long: float = -1.5
    z_entry_short: float = 1.5
    
    # SL/TP
    atr_period: int = 14
    sl_multiplier: float = 1.5
    tp_multiplier: float = 2.0


@dataclass
class Position:
    """Open position during backtest."""
    side: str
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal


class SimpleBacktestEngine:
    """
    Simplified single-timeframe backtester.
    
    Uses 4H candles for both trend filter and entry signals.
    """
    
    def __init__(self, config: SimpleBacktestConfig = None):
        self.config = config or SimpleBacktestConfig()
        self.repo = CandleRepository()
        
        # State
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestMetrics:
        """Run backtest."""
        logger.info(f"Starting simplified backtest: {start_date.date()} to {end_date.date()}")
        
        # Reset state
        self._reset()
        
        # Load candles
        candles = self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            start_time=start_date,
            end_time=end_date,
        )
        
        if not candles:
            logger.error("No candle data available")
            return calculate_metrics([], self.config.starting_equity)
        
        logger.info(f"Loaded {len(candles)} candles")
        
        # Need enough history for EMA200
        min_history = max(self.config.ema_slow, self.config.lookback) + 10
        
        for i in range(min_history, len(candles)):
            history = candles[:i+1]
            current = candles[i]
            
            # Check exit first
            if self.has_position:
                exit_reason = self._check_exit(current)
                if exit_reason:
                    self._close_position(current, exit_reason)
            
            # Generate signal if no position
            if not self.has_position:
                signal = self._generate_signal(history)
                if signal:
                    self._open_position(signal, current, history)
            
            # Record equity
            self._equity_curve.append((current.timestamp, self._equity))
        
        # Close remaining position
        if self.has_position and candles:
            self._close_position(candles[-1], "END_OF_BACKTEST")
        
        metrics = calculate_metrics(self._trades, self.config.starting_equity)
        
        logger.info(f"Backtest complete: {len(self._trades)} trades")
        
        return metrics
    
    def get_trades(self) -> List[TradeResult]:
        return self._trades.copy()
    
    def get_equity_curve(self) -> List[Tuple[datetime, Decimal]]:
        return self._equity_curve.copy()
    
    def _reset(self) -> None:
        self._position = None
        self._trades = []
        self._equity = self.config.starting_equity
        self._equity_curve = []
    
    def _generate_signal(self, candles: List[Candle]) -> Optional[dict]:
        """Generate trading signal from candle history."""
        closes = [c.close for c in candles]
        
        # Calculate EMAs
        ema_fast = calculate_ema(closes, self.config.ema_fast)
        ema_slow = calculate_ema(closes, self.config.ema_slow)
        
        if ema_fast is None or ema_slow is None:
            return None
        
        # Check EMA distance
        distance_pct = abs(float(ema_fast - ema_slow) / float(ema_slow)) * 100
        
        if distance_pct < self.config.ema_distance_threshold:
            return None  # FLAT - no clear trend
        
        # Determine bias
        bias = Bias.LONG if ema_fast > ema_slow else Bias.SHORT
        
        # Calculate Z-score
        current_close = candles[-1].close
        z_score = calculate_z_score(closes, current_close, self.config.lookback)
        
        if z_score is None:
            return None
        
        # Calculate EMA20 for additional filter
        ema20 = calculate_ema(closes, 20)
        if ema20 is None:
            return None
        
        # Check entry conditions
        entry_signal = None
        
        if bias == Bias.LONG:
            # LONG: z <= -1.5 AND Close < EMA20
            if z_score <= self.config.z_entry_long and current_close < ema20:
                entry_signal = "LONG"
        else:  # SHORT
            # SHORT: z >= +1.5 AND Close > EMA20
            if z_score >= self.config.z_entry_short and current_close > ema20:
                entry_signal = "SHORT"
        
        if entry_signal is None:
            return None
        
        # Calculate ATR
        atr = calculate_atr(candles, self.config.atr_period)
        if atr is None:
            return None
        
        return {
            "side": entry_signal,
            "z_score": z_score,
            "atr": atr,
            "ema_fast": ema_fast,
            "ema_slow": ema_slow,
        }
    
    def _check_exit(self, candle: Candle) -> Optional[str]:
        """Check if position should be exited."""
        if not self._position:
            return None
        
        pos = self._position
        
        if pos.side == "LONG":
            if candle.low <= pos.stop_loss:
                return "STOP_LOSS"
            if candle.high >= pos.take_profit:
                return "TAKE_PROFIT"
        else:  # SHORT
            if candle.high >= pos.stop_loss:
                return "STOP_LOSS"
            if candle.low <= pos.take_profit:
                return "TAKE_PROFIT"
        
        return None
    
    def _open_position(
        self,
        signal: dict,
        candle: Candle,
        history: List[Candle],
    ) -> None:
        """Open a new position."""
        entry_price = candle.close
        atr = signal["atr"]
        side = signal["side"]
        
        # Calculate SL/TP
        sl_distance = atr * Decimal(str(self.config.sl_multiplier))
        tp_distance = atr * Decimal(str(self.config.tp_multiplier))
        
        if side == "LONG":
            sl = entry_price - sl_distance
            tp = entry_price + tp_distance
        else:
            sl = entry_price + sl_distance
            tp = entry_price - tp_distance
        
        # Calculate position size
        stop_distance = abs(entry_price - sl)
        risk_amount = self._equity * self.config.risk_per_trade
        
        if stop_distance > 0:
            quantity = risk_amount / stop_distance
        else:
            return
        
        self._position = Position(
            side=side,
            entry_price=entry_price,
            entry_time=candle.timestamp,
            quantity=quantity,
            stop_loss=sl,
            take_profit=tp,
            risk_amount=risk_amount,
        )
        
        logger.debug(
            f"OPEN {side} @ {entry_price} | SL: {sl:.2f} | TP: {tp:.2f} | "
            f"Z: {signal['z_score']:.2f}"
        )
    
    def _close_position(self, candle: Candle, reason: str) -> None:
        """Close current position."""
        if not self._position:
            return
        
        pos = self._position
        
        # Determine exit price
        if reason == "STOP_LOSS":
            exit_price = pos.stop_loss
        elif reason == "TAKE_PROFIT":
            exit_price = pos.take_profit
        else:
            exit_price = candle.close
        
        # Calculate PnL
        if pos.side == "LONG":
            pnl = (exit_price - pos.entry_price) * pos.quantity
        else:
            pnl = (pos.entry_price - exit_price) * pos.quantity
        
        pnl_percent = float(pnl / self._equity) if self._equity > 0 else 0
        pnl_r = float(pnl / pos.risk_amount) if pos.risk_amount > 0 else 0
        duration = (candle.timestamp - pos.entry_time).total_seconds() / 3600
        
        trade = TradeResult(
            entry_price=pos.entry_price,
            exit_price=exit_price,
            side="BUY" if pos.side == "LONG" else "SELL",
            quantity=pos.quantity,
            pnl=pnl,
            pnl_percent=pnl_percent,
            pnl_r=pnl_r,
            entry_time=pos.entry_time.isoformat(),
            exit_time=candle.timestamp.isoformat(),
            exit_reason=reason,
            duration_hours=duration,
        )
        
        self._trades.append(trade)
        self._equity += pnl
        
        logger.debug(f"CLOSE {pos.side} @ {exit_price} | {reason} | PnL: {pnl:.2f} ({pnl_r:.2f}R)")
        
        self._position = None
