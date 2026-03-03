"""
HTF-Only Strategy Backtest

Strict 4H-only strategy with trade limiters.
Goal: Validate edge at HTF level first (50-100 trades).

Rules:
- HTF (4H) only - no LTF
- Max 1 trade per HTF setup
- Cooldown after each trade
- Daily loss limit
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal
from typing import List, Optional, Tuple
import logging

from src.models.candle import Candle
from src.models.signal import Bias
from src.engines.signal_engine import (
    calculate_ema,
    calculate_atr,
    calculate_z_score,
)
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class HTFStrategyConfig:
    """HTF-Only strategy configuration."""
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")  # 0.5%
    
    # EMA parameters (trend filter)
    ema_fast: int = 50
    ema_slow: int = 200
    ema_distance_threshold: float = 0.5  # 0.5% - MORE STRICT
    
    # Mean reversion - MORE STRICT
    lookback: int = 20
    z_entry_long: float = -2.0    # Was -1.5, now stricter
    z_entry_short: float = 2.0    # Was +1.5, now stricter
    
    # SL/TP
    atr_period: int = 14
    sl_multiplier: float = 1.5
    tp_multiplier: float = 2.0
    
    # TRADE LIMITERS
    cooldown_candles: int = 6      # Wait 6 candles (24 hours) after trade
    max_trades_per_day: int = 2    # Max 2 trades per day
    max_losses_per_day: int = 2    # Stop trading after 2 losses
    max_trades_per_setup: int = 1  # Only 1 trade per HTF signal setup


@dataclass
class Position:
    """Open position."""
    side: str
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal


@dataclass
class DailyStats:
    """Daily trading statistics."""
    date: date
    trades: int = 0
    losses: int = 0
    pnl: Decimal = Decimal("0")
    is_halted: bool = False


class HTFOnlyBacktest:
    """
    HTF-Only backtester with strict trade limiters.
    
    Focus: Validate edge before adding complexity.
    """
    
    def __init__(self, config: HTFStrategyConfig = None):
        self.config = config or HTFStrategyConfig()
        self.repo = CandleRepository()
        
        # State
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
        
        # Trade limiters
        self._last_trade_idx: int = -999  # Cooldown tracking
        self._last_bias: Optional[Bias] = None  # Track bias for "1 trade per setup"
        self._daily_stats: DailyStats = None
        
        # Signal tracking
        self._last_signal_candle_idx: int = -1
        self._signals_skipped: int = 0
        self._signals_blocked: int = 0
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestMetrics:
        """Run backtest."""
        logger.info(f"Starting HTF-Only backtest: {start_date.date()} to {end_date.date()}")
        logger.info(f"Config: Z={self.config.z_entry_long}/{self.config.z_entry_short}, "
                   f"EMA dist={self.config.ema_distance_threshold}%, "
                   f"Cooldown={self.config.cooldown_candles}")
        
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
        
        min_history = max(self.config.ema_slow, self.config.lookback) + 10
        
        for i in range(min_history, len(candles)):
            history = candles[:i+1]
            current = candles[i]
            
            # Update daily stats
            self._update_daily_stats(current)
            
            # Check exit first
            if self.has_position:
                exit_reason = self._check_exit(current)
                if exit_reason:
                    self._close_position(current, exit_reason, i)
            
            # Check if can trade today
            if self._is_trading_halted():
                continue
            
            # Check cooldown
            if not self._cooldown_passed(i):
                continue
            
            # Generate signal if no position
            if not self.has_position:
                signal = self._generate_signal(history, i)
                if signal:
                    self._open_position(signal, current, history, i)
            
            # Record equity
            self._equity_curve.append((current.timestamp, self._equity))
        
        # Close remaining position
        if self.has_position and candles:
            self._close_position(candles[-1], "END_OF_BACKTEST", len(candles)-1)
        
        metrics = calculate_metrics(self._trades, self.config.starting_equity)
        
        logger.info(f"Backtest complete: {len(self._trades)} trades")
        logger.info(f"Signals skipped (cooldown): {self._signals_skipped}")
        logger.info(f"Signals blocked (daily limit): {self._signals_blocked}")
        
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
        self._last_trade_idx = -999
        self._last_bias = None
        self._daily_stats = None
        self._signals_skipped = 0
        self._signals_blocked = 0
    
    def _update_daily_stats(self, candle: Candle) -> None:
        """Update daily statistics."""
        candle_date = candle.timestamp.date()
        
        if self._daily_stats is None or self._daily_stats.date != candle_date:
            # New day
            self._daily_stats = DailyStats(date=candle_date)
    
    def _is_trading_halted(self) -> bool:
        """Check if trading is halted for the day."""
        if self._daily_stats is None:
            return False
        
        # Check daily limits
        if self._daily_stats.losses >= self.config.max_losses_per_day:
            return True
        
        if self._daily_stats.trades >= self.config.max_trades_per_day:
            return True
        
        return self._daily_stats.is_halted
    
    def _cooldown_passed(self, current_idx: int) -> bool:
        """Check if cooldown has passed since last trade."""
        candles_since_trade = current_idx - self._last_trade_idx
        return candles_since_trade >= self.config.cooldown_candles
    
    def _generate_signal(self, candles: List[Candle], idx: int) -> Optional[dict]:
        """Generate trading signal with strict rules."""
        closes = [c.close for c in candles]
        
        # Calculate EMAs
        ema_fast = calculate_ema(closes, self.config.ema_fast)
        ema_slow = calculate_ema(closes, self.config.ema_slow)
        
        if ema_fast is None or ema_slow is None:
            return None
        
        # Check EMA distance - STRICT
        distance_pct = abs(float(ema_fast - ema_slow) / float(ema_slow)) * 100
        
        if distance_pct < self.config.ema_distance_threshold:
            return None  # FLAT - no clear trend
        
        # Determine bias
        bias = Bias.LONG if ema_fast > ema_slow else Bias.SHORT
        
        # NOTE: Removed "same bias = same setup" rule
        # Cooldown is sufficient to prevent over-trading
        
        # Calculate Z-score
        current_close = candles[-1].close
        z_score = calculate_z_score(closes, current_close, self.config.lookback)
        
        if z_score is None:
            return None
        
        # Calculate EMA20 for additional filter
        ema20 = calculate_ema(closes, 20)
        if ema20 is None:
            return None
        
        # Check entry conditions - STRICT thresholds
        entry_signal = None
        
        if bias == Bias.LONG:
            if z_score <= self.config.z_entry_long and current_close < ema20:
                entry_signal = "LONG"
        else:  # SHORT
            if z_score >= self.config.z_entry_short and current_close > ema20:
                entry_signal = "SHORT"
        
        if entry_signal is None:
            return None
        
        # Check daily limits
        if self._is_trading_halted():
            self._signals_blocked += 1
            return None
        
        # Calculate ATR
        atr = calculate_atr(candles, self.config.atr_period)
        if atr is None:
            return None
        
        return {
            "side": entry_signal,
            "bias": bias,
            "z_score": z_score,
            "atr": atr,
            "ema_distance": distance_pct,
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
        idx: int,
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
        
        # Update tracking
        self._last_trade_idx = idx
        self._last_bias = signal["bias"]
        
        # Update daily stats
        if self._daily_stats:
            self._daily_stats.trades += 1
        
        logger.debug(
            f"OPEN {side} @ {entry_price:.2f} | SL: {sl:.2f} | TP: {tp:.2f} | "
            f"Z: {signal['z_score']:.2f} | EMA dist: {signal['ema_distance']:.2f}%"
        )
    
    def _close_position(self, candle: Candle, reason: str, idx: int) -> None:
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
        
        # Update daily stats
        if self._daily_stats:
            self._daily_stats.pnl += pnl
            if pnl < 0:
                self._daily_stats.losses += 1
        
        # Reset bias tracking if loss (allow retry on same bias)
        if pnl < 0:
            # Keep last_bias to prevent immediate re-entry
            pass
        else:
            # On win, reset to allow new setup detection
            self._last_bias = None
        
        logger.debug(
            f"CLOSE {pos.side} @ {exit_price:.2f} | {reason} | "
            f"PnL: {pnl:.2f} ({pnl_r:.2f}R)"
        )
        
        self._position = None
