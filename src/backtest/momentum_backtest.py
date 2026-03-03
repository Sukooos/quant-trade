"""
Momentum Strategy Backtest

Backtest engine for Donchian Channel Breakout strategy.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from decimal import Decimal
from typing import List, Optional, Tuple

from src.models.candle import Candle
from src.strategies.momentum_strategy import (
    MomentumStrategy,
    MomentumConfig,
    calculate_donchian,
)
from src.engines.signal_engine import calculate_atr
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class MomentumBacktestConfig:
    """Backtest configuration."""
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")
    
    # Strategy config
    strategy: MomentumConfig = field(default_factory=MomentumConfig)
    
    # Trade limiters
    cooldown_candles: int = 2
    max_trades_per_day: int = 3
    max_losses_per_day: int = 2


@dataclass
class Position:
    side: str
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal
    breakeven_activated: bool = False


@dataclass
class DailyStats:
    date: date
    trades: int = 0
    losses: int = 0


class MomentumBacktest:
    """
    Backtester for momentum/breakout strategy.
    """
    
    def __init__(self, config: MomentumBacktestConfig = None):
        self.config = config or MomentumBacktestConfig()
        self.strategy = MomentumStrategy(self.config.strategy)
        self.repo = CandleRepository()
        
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
        
        self._last_trade_idx: int = -999
        self._daily_stats: DailyStats = None
        
        # Tracking
        self._breakouts_detected: int = 0
        self._signals_filtered: int = 0
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestMetrics:
        """Run backtest."""
        logger.info(f"Starting Momentum backtest: {start_date.date()} to {end_date.date()}")
        
        self._reset()
        
        candles = self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            start_time=start_date,
            end_time=end_date,
        )
        
        if not candles:
            logger.error("No candle data")
            return calculate_metrics([], self.config.starting_equity)
        
        logger.info(f"Loaded {len(candles)} candles")
        
        min_history = max(
            self.config.strategy.donchian_period,
            self.config.strategy.ema_slow,
            self.config.strategy.volume_lookback,
        ) + 20
        
        for i in range(min_history, len(candles)):
            history = candles[:i+1]
            current = candles[i]
            
            self._update_daily_stats(current)
            
            # Check exit
            if self.has_position:
                # Check trailing stop (breakeven)
                self._check_trailing_stop(current)
                
                exit_reason = self._check_exit(current)
                if exit_reason:
                    self._close_position(current, exit_reason, i)
            
            # Check if can trade
            if self._is_halted():
                continue
            
            if not self._cooldown_passed(i):
                continue
            
            # Generate signal
            if not self.has_position:
                signal = self.strategy.generate_signal(history)
                if signal:
                    self._breakouts_detected += 1
                    self._open_position(signal, current, i)
            
            self._equity_curve.append((current.timestamp, self._equity))
        
        # Close remaining
        if self.has_position and candles:
            self._close_position(candles[-1], "END", len(candles)-1)
        
        metrics = calculate_metrics(self._trades, self.config.starting_equity)
        
        logger.info(f"Backtest complete: {len(self._trades)} trades")
        logger.info(f"Breakouts detected: {self._breakouts_detected}")
        
        return metrics
    
    def get_trades(self) -> List[TradeResult]:
        return self._trades.copy()
    
    def get_equity_curve(self) -> List[Tuple[datetime, Decimal]]:
        return self._equity_curve.copy()
    
    def _reset(self):
        self._position = None
        self._trades = []
        self._equity = self.config.starting_equity
        self._equity_curve = []
        self._last_trade_idx = -999
        self._daily_stats = None
        self._breakouts_detected = 0
        self._signals_filtered = 0
    
    def _update_daily_stats(self, candle: Candle):
        candle_date = candle.timestamp.date()
        if self._daily_stats is None or self._daily_stats.date != candle_date:
            self._daily_stats = DailyStats(date=candle_date)
    
    def _is_halted(self) -> bool:
        if self._daily_stats is None:
            return False
        return (self._daily_stats.losses >= self.config.max_losses_per_day or
                self._daily_stats.trades >= self.config.max_trades_per_day)
    
    def _cooldown_passed(self, idx: int) -> bool:
        return idx - self._last_trade_idx >= self.config.cooldown_candles
    
    def _check_trailing_stop(self, candle: Candle):
        """Move SL to breakeven after 1R profit."""
        if not self._position or self._position.breakeven_activated:
            return
        
        pos = self._position
        
        if pos.side == "LONG":
            # Check if price moved 1R in our favor
            current_profit = candle.high - pos.entry_price
            risk = pos.entry_price - pos.stop_loss
            
            if risk > 0 and current_profit >= risk:
                pos.stop_loss = pos.entry_price  # Move to breakeven
                pos.breakeven_activated = True
                logger.debug(f"BREAKEVEN activated @ {pos.entry_price}")
        else:
            current_profit = pos.entry_price - candle.low
            risk = pos.stop_loss - pos.entry_price
            
            if risk > 0 and current_profit >= risk:
                pos.stop_loss = pos.entry_price
                pos.breakeven_activated = True
                logger.debug(f"BREAKEVEN activated @ {pos.entry_price}")
    
    def _check_exit(self, candle: Candle) -> Optional[str]:
        if not self._position:
            return None
        
        pos = self._position
        
        if pos.side == "LONG":
            if candle.low <= pos.stop_loss:
                return "SL" if not pos.breakeven_activated else "BE"
            if candle.high >= pos.take_profit:
                return "TP"
        else:
            if candle.high >= pos.stop_loss:
                return "SL" if not pos.breakeven_activated else "BE"
            if candle.low <= pos.take_profit:
                return "TP"
        
        return None
    
    def _open_position(self, signal: dict, candle: Candle, idx: int):
        entry_price = candle.close
        side = signal["side"]
        atr = signal["atr"]
        
        sl, tp = self.strategy.calculate_sl_tp(entry_price, side, atr)
        
        stop_dist = abs(entry_price - sl)
        risk_amt = self._equity * self.config.risk_per_trade
        qty = risk_amt / stop_dist if stop_dist > 0 else Decimal("0")
        
        if qty == 0:
            return
        
        self._position = Position(
            side=side,
            entry_price=entry_price,
            entry_time=candle.timestamp,
            quantity=qty,
            stop_loss=sl,
            take_profit=tp,
            risk_amount=risk_amt,
        )
        
        self._last_trade_idx = idx
        if self._daily_stats:
            self._daily_stats.trades += 1
        
        logger.debug(
            f"OPEN {side} @ {entry_price:.2f} | "
            f"Breakout: {signal['breakout_level']:.2f} | "
            f"Vol: {signal['volume_ratio']:.2f}x"
        )
    
    def _close_position(self, candle: Candle, reason: str, idx: int):
        if not self._position:
            return
        
        pos = self._position
        
        if reason in ["SL", "BE"]:
            exit_price = pos.stop_loss
        elif reason == "TP":
            exit_price = pos.take_profit
        else:
            exit_price = candle.close
        
        if pos.side == "LONG":
            pnl = (exit_price - pos.entry_price) * pos.quantity
        else:
            pnl = (pos.entry_price - exit_price) * pos.quantity
        
        pnl_pct = float(pnl / self._equity) if self._equity > 0 else 0
        pnl_r = float(pnl / pos.risk_amount) if pos.risk_amount > 0 else 0
        duration = (candle.timestamp - pos.entry_time).total_seconds() / 3600
        
        trade = TradeResult(
            entry_price=pos.entry_price,
            exit_price=exit_price,
            side="BUY" if pos.side == "LONG" else "SELL",
            quantity=pos.quantity,
            pnl=pnl,
            pnl_percent=pnl_pct,
            pnl_r=pnl_r,
            entry_time=pos.entry_time.isoformat(),
            exit_time=candle.timestamp.isoformat(),
            exit_reason=reason,
            duration_hours=duration,
        )
        
        self._trades.append(trade)
        self._equity += pnl
        
        if self._daily_stats and pnl < 0:
            self._daily_stats.losses += 1
        
        logger.debug(f"CLOSE {pos.side} @ {exit_price:.2f} | {reason} | {pnl_r:.2f}R")
        
        self._position = None
