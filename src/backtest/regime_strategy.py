"""
HTF Strategy with Regime Filter

Mean reversion strategy with regime gate.
Only trades when market is RANGING (sideways).
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from decimal import Decimal
from typing import List, Optional, Tuple

from src.models.candle import Candle
from src.models.signal import Bias
from src.engines.signal_engine import (
    calculate_ema,
    calculate_atr,
    calculate_z_score,
)
from src.engines.regime_detector import (
    MarketRegime,
    is_ranging_market,
    get_regime,
    RegimeMetrics,
)
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class RegimeStrategyConfig:
    """Strategy configuration with regime filter."""
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")
    
    # LOCKED base parameters (best from testing)
    ema_fast: int = 50
    ema_slow: int = 200
    ema_distance_threshold: float = 0.3
    
    lookback: int = 20
    z_entry_long: float = -1.8
    z_entry_short: float = 1.8
    
    atr_period: int = 14
    sl_multiplier: float = 1.5
    tp_multiplier: float = 2.0
    
    # Trade limiters
    cooldown_candles: int = 4
    max_trades_per_day: int = 2
    max_losses_per_day: int = 2
    
    # REGIME FILTER
    regime_enabled: bool = True
    choppiness_threshold: float = 50.0  # CI > this = ranging
    allow_trending: bool = False  # Only trade ranging by default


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
    regime_skips: int = 0


class RegimeFilterBacktest:
    """
    HTF Strategy with Regime Gate.
    
    Only enters trades when market is in RANGING regime.
    Mean reversion works best in sideways markets.
    """
    
    def __init__(self, config: RegimeStrategyConfig = None):
        self.config = config or RegimeStrategyConfig()
        self.repo = CandleRepository()
        
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
        
        self._last_trade_idx: int = -999
        self._daily_stats: DailyStats = None
        
        # Tracking
        self._regime_stats = {
            MarketRegime.RANGING: 0,
            MarketRegime.TRENDING: 0,
            MarketRegime.VOLATILE: 0,
            MarketRegime.UNKNOWN: 0,
        }
        self._signals_blocked_regime: int = 0
        self._trades_by_regime: dict = {}
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestMetrics:
        """Run backtest with regime filter."""
        logger.info(f"Starting Regime-Filtered backtest: {start_date.date()} to {end_date.date()}")
        logger.info(f"Regime filter: {'ENABLED' if self.config.regime_enabled else 'DISABLED'}")
        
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
        
        min_history = max(self.config.ema_slow, 50) + 10
        
        for i in range(min_history, len(candles)):
            history = candles[:i+1]
            current = candles[i]
            
            self._update_daily_stats(current)
            
            # Track regime
            regime, metrics = get_regime(history)
            self._regime_stats[regime] += 1
            
            # Check exit
            if self.has_position:
                exit_reason = self._check_exit(current)
                if exit_reason:
                    self._close_position(current, exit_reason, i, regime)
            
            # Check if can trade
            if self._is_halted():
                continue
            
            if not self._cooldown_passed(i):
                continue
            
            # REGIME GATE
            if self.config.regime_enabled:
                if regime != MarketRegime.RANGING:
                    if not self.config.allow_trending:
                        self._signals_blocked_regime += 1
                        continue
            
            # Generate signal
            if not self.has_position:
                signal = self._generate_signal(history)
                if signal:
                    self._open_position(signal, current, i, regime)
            
            self._equity_curve.append((current.timestamp, self._equity))
        
        # Close remaining
        if self.has_position and candles:
            regime, _ = get_regime(candles)
            self._close_position(candles[-1], "END", len(candles)-1, regime)
        
        metrics = calculate_metrics(self._trades, self.config.starting_equity)
        
        # Log regime stats
        logger.info(f"Backtest complete: {len(self._trades)} trades")
        logger.info(f"Regime distribution:")
        for reg, count in self._regime_stats.items():
            pct = count / sum(self._regime_stats.values()) * 100 if sum(self._regime_stats.values()) > 0 else 0
            logger.info(f"  {reg.value}: {count} ({pct:.1f}%)")
        logger.info(f"Signals blocked by regime: {self._signals_blocked_regime}")
        
        return metrics
    
    def get_trades(self) -> List[TradeResult]:
        return self._trades.copy()
    
    def get_equity_curve(self) -> List[Tuple[datetime, Decimal]]:
        return self._equity_curve.copy()
    
    def get_regime_stats(self) -> dict:
        return self._regime_stats.copy()
    
    def _reset(self):
        self._position = None
        self._trades = []
        self._equity = self.config.starting_equity
        self._equity_curve = []
        self._last_trade_idx = -999
        self._daily_stats = None
        self._regime_stats = {r: 0 for r in MarketRegime}
        self._signals_blocked_regime = 0
        self._trades_by_regime = {}
    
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
    
    def _generate_signal(self, candles: List[Candle]) -> Optional[dict]:
        closes = [c.close for c in candles]
        
        ema_fast = calculate_ema(closes, self.config.ema_fast)
        ema_slow = calculate_ema(closes, self.config.ema_slow)
        
        if not ema_fast or not ema_slow:
            return None
        
        distance_pct = abs(float(ema_fast - ema_slow) / float(ema_slow)) * 100
        
        if distance_pct < self.config.ema_distance_threshold:
            return None
        
        bias = Bias.LONG if ema_fast > ema_slow else Bias.SHORT
        
        current_close = candles[-1].close
        z_score = calculate_z_score(closes, current_close, self.config.lookback)
        if z_score is None:
            return None
        
        ema20 = calculate_ema(closes, 20)
        if not ema20:
            return None
        
        entry_signal = None
        if bias == Bias.LONG and z_score <= self.config.z_entry_long and current_close < ema20:
            entry_signal = "LONG"
        elif bias == Bias.SHORT and z_score >= self.config.z_entry_short and current_close > ema20:
            entry_signal = "SHORT"
        
        if not entry_signal:
            return None
        
        atr = calculate_atr(candles, self.config.atr_period)
        if not atr:
            return None
        
        return {"side": entry_signal, "z_score": z_score, "atr": atr}
    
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
    
    def _open_position(self, signal: dict, candle: Candle, idx: int, regime: MarketRegime):
        entry_price = candle.close
        atr = signal["atr"]
        side = signal["side"]
        
        sl_dist = atr * Decimal(str(self.config.sl_multiplier))
        tp_dist = atr * Decimal(str(self.config.tp_multiplier))
        
        if side == "LONG":
            sl, tp = entry_price - sl_dist, entry_price + tp_dist
        else:
            sl, tp = entry_price + sl_dist, entry_price - tp_dist
        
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
        
        # Track by regime
        if regime.value not in self._trades_by_regime:
            self._trades_by_regime[regime.value] = []
        
        logger.debug(f"OPEN {side} @ {entry_price:.2f} | Regime: {regime.value}")
    
    def _close_position(self, candle: Candle, reason: str, idx: int, regime: MarketRegime):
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
