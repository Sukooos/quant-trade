"""
Trend Following Backtest
"""

from dataclasses import dataclass, field
from datetime import datetime, date
from decimal import Decimal
from typing import List, Optional, Tuple

from src.models.candle import Candle
from src.strategies.trend_follow_strategy import (
    TrendFollowStrategy,
    TrendFollowConfig,
)
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class TrendBacktestConfig:
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")
    strategy: TrendFollowConfig = field(default_factory=TrendFollowConfig)
    cooldown_candles: int = 3
    max_trades_per_day: int = 2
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


@dataclass
class DailyStats:
    date: date
    trades: int = 0
    losses: int = 0


class TrendFollowBacktest:
    def __init__(self, config: TrendBacktestConfig = None):
        self.config = config or TrendBacktestConfig()
        self.strategy = TrendFollowStrategy(self.config.strategy)
        self.repo = CandleRepository()
        
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
        self._last_trade_idx: int = -999
        self._daily_stats: DailyStats = None
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(self, start_date: datetime, end_date: datetime) -> BacktestMetrics:
        logger.info(f"Starting Trend Follow backtest: {start_date.date()} to {end_date.date()}")
        
        self._reset()
        
        candles = self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            start_time=start_date,
            end_time=end_date,
        )
        
        if not candles:
            return calculate_metrics([], self.config.starting_equity)
        
        logger.info(f"Loaded {len(candles)} candles")
        
        min_hist = self.config.strategy.ema_trend + 20
        
        for i in range(min_hist, len(candles)):
            history = candles[:i+1]
            current = candles[i]
            
            self._update_daily(current)
            
            if self.has_position:
                exit_reason = self._check_exit(current)
                if exit_reason:
                    self._close(current, exit_reason, i)
            
            if self._is_halted() or not self._cooldown_passed(i):
                continue
            
            if not self.has_position:
                signal = self.strategy.generate_signal(history, i)
                if signal:
                    self._open(signal, current, i)
            
            self._equity_curve.append((current.timestamp, self._equity))
        
        if self.has_position and candles:
            self._close(candles[-1], "END", len(candles)-1)
        
        return calculate_metrics(self._trades, self.config.starting_equity)
    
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
    
    def _update_daily(self, candle: Candle):
        d = candle.timestamp.date()
        if self._daily_stats is None or self._daily_stats.date != d:
            self._daily_stats = DailyStats(date=d)
    
    def _is_halted(self) -> bool:
        if not self._daily_stats:
            return False
        return (self._daily_stats.losses >= self.config.max_losses_per_day or
                self._daily_stats.trades >= self.config.max_trades_per_day)
    
    def _cooldown_passed(self, idx: int) -> bool:
        return idx - self._last_trade_idx >= self.config.cooldown_candles
    
    def _check_exit(self, candle: Candle) -> Optional[str]:
        if not self._position:
            return None
        pos = self._position
        if pos.side == "LONG":
            if candle.low <= pos.stop_loss:
                return "SL"
            if candle.high >= pos.take_profit:
                return "TP"
        else:
            if candle.high >= pos.stop_loss:
                return "SL"
            if candle.low <= pos.take_profit:
                return "TP"
        return None
    
    def _open(self, signal: dict, candle: Candle, idx: int):
        entry = candle.close
        side = signal["side"]
        atr = signal["atr"]
        
        sl, tp = self.strategy.calculate_sl_tp(entry, side, atr)
        stop_dist = abs(entry - sl)
        risk = self._equity * self.config.risk_per_trade
        qty = risk / stop_dist if stop_dist > 0 else Decimal("0")
        
        if qty == 0:
            return
        
        self._position = Position(
            side=side,
            entry_price=entry,
            entry_time=candle.timestamp,
            quantity=qty,
            stop_loss=sl,
            take_profit=tp,
            risk_amount=risk,
        )
        
        self._last_trade_idx = idx
        if self._daily_stats:
            self._daily_stats.trades += 1
        
        logger.debug(f"OPEN {side} @ {entry:.2f}")
    
    def _close(self, candle: Candle, reason: str, idx: int):
        if not self._position:
            return
        
        pos = self._position
        
        if reason == "SL":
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
        
        self._trades.append(TradeResult(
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
        ))
        
        self._equity += pnl
        if self._daily_stats and pnl < 0:
            self._daily_stats.losses += 1
        
        logger.debug(f"CLOSE {pos.side} | {reason} | {pnl_r:.2f}R")
        self._position = None
