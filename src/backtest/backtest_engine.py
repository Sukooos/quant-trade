"""
Backtest Engine

Event-driven backtester for signal strategy validation.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import List, Optional, Dict, Tuple
import logging

from src.models.candle import Candle
from src.models.signal import Signal, Bias
from src.engines.signal_engine import (
    SignalEngine,
    HTFConfig,
    LTFConfig,
    RiskConfig,
    calculate_atr,
)
from src.backtest.metrics import TradeResult, BacktestMetrics, calculate_metrics
from src.backtest.edge_filters import EdgeFilter, EdgeConfig, create_default_edge_filter
from src.repositories.candle_repo import CandleRepository
from src.utils.logger import get_logger
from src.utils.time_utils import parse_timeframe_minutes


logger = get_logger(__name__)


@dataclass
class BacktestConfig:
    """Backtest configuration."""
    symbol: str = "BTC/USDT:USDT"
    htf_timeframe: str = "4h"
    ltf_timeframe: str = "15m"
    starting_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.005")  # 0.5%
    
    # Signal parameters
    htf_config: HTFConfig = field(default_factory=HTFConfig)
    ltf_config: LTFConfig = field(default_factory=LTFConfig)
    risk_config: RiskConfig = field(default_factory=RiskConfig)
    
    # Edge filter configuration (validated improvements)
    edge_config: EdgeConfig = field(default_factory=EdgeConfig)


@dataclass
class Position:
    """Open position during backtest."""
    side: str  # "LONG" or "SHORT"
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal  # Amount risked for R calculation


class BacktestEngine:
    """
    Event-driven backtester.
    
    Simulates trading on historical data using the signal strategy.
    Includes validated edge filters for improved expectancy and tail risk.
    """
    
    def __init__(self, config: BacktestConfig = None):
        self.config = config or BacktestConfig()
        self.signal_engine = SignalEngine(
            htf_config=self.config.htf_config,
            ltf_config=self.config.ltf_config,
            risk_config=self.config.risk_config,
        )
        self.repo = CandleRepository()
        
        # Edge filter for validated improvements
        self.edge_filter = EdgeFilter(self.config.edge_config)
        
        # State
        self._position: Optional[Position] = None
        self._trades: List[TradeResult] = []
        self._equity: Decimal = self.config.starting_equity
        self._equity_curve: List[Tuple[datetime, Decimal]] = []
        self._filtered_signals: int = 0  # Track filtered entries
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestMetrics:
        """
        Run backtest over date range.
        
        Args:
            start_date: Start of backtest period
            end_date: End of backtest period
            
        Returns:
            BacktestMetrics with results
        """
        logger.info(f"Starting backtest: {start_date} to {end_date}")
        logger.info(f"Symbol: {self.config.symbol}")
        logger.info(f"Starting equity: {self.config.starting_equity}")
        
        # Reset state
        self._reset()
        
        # Load all candles
        htf_candles = self._load_candles(
            self.config.htf_timeframe,
            start_date,
            end_date,
        )
        
        ltf_candles = self._load_candles(
            self.config.ltf_timeframe,
            start_date,
            end_date,
        )
        
        if not htf_candles or not ltf_candles:
            logger.error("No candle data available")
            return calculate_metrics([], self.config.starting_equity)
        
        logger.info(f"Loaded {len(htf_candles)} HTF candles, {len(ltf_candles)} LTF candles")
        
        # Build lookup for HTF by timestamp
        htf_by_time = {c.timestamp: c for c in htf_candles}
        
        # We need enough HTF history for EMA200
        htf_minutes = parse_timeframe_minutes(self.config.htf_timeframe)
        min_htf_history = 200  # Need 200 candles for EMA200
        
        # Process LTF candles (the main event loop)
        htf_history: List[Candle] = []
        ltf_history: List[Candle] = []
        
        for i, ltf_candle in enumerate(ltf_candles):
            # Update LTF history
            ltf_history.append(ltf_candle)
            
            # Keep only recent LTF history (for memory efficiency)
            if len(ltf_history) > 100:
                ltf_history = ltf_history[-100:]
            
            # Find corresponding HTF candle
            # HTF candle that contains this LTF timestamp
            htf_candle = self._find_htf_candle(
                ltf_candle.timestamp,
                htf_candles,
                i,
            )
            
            if htf_candle and htf_candle not in htf_history:
                htf_history.append(htf_candle)
            
            # Skip if not enough HTF history
            if len(htf_history) < min_htf_history:
                continue
            
            # Check for exit if position open
            if self.has_position:
                exit_reason = self._check_exit(ltf_candle)
                if exit_reason:
                    self._close_position(ltf_candle, exit_reason)
            
            # Generate signal if no position
            if not self.has_position:
                signal = self.signal_engine.generate_signal(
                    htf_candles=htf_history[-250:],
                    ltf_candles=ltf_history,
                    has_open_position=False,
                )
                
                if signal:
                    # Apply edge filter before entry
                    should_enter, filter_reason = self.edge_filter.should_enter(
                        entry_time=ltf_candle.timestamp
                    )
                    
                    if should_enter:
                        self._open_position(signal, ltf_candle, ltf_history)
                    else:
                        self._filtered_signals += 1
                        logger.debug(f"Signal filtered: {filter_reason}")
            
            # Record equity curve
            self._equity_curve.append((ltf_candle.timestamp, self._equity))
        
        # Close any remaining position at end
        if self.has_position and ltf_candles:
            self._close_position(ltf_candles[-1], "END_OF_BACKTEST")
        
        # Calculate metrics
        metrics = calculate_metrics(self._trades, self.config.starting_equity)
        
        logger.info(f"Backtest complete: {len(self._trades)} trades")
        logger.info(f"Filtered signals: {self._filtered_signals}")
        logger.info(f"Final equity: {self._equity}")
        
        return metrics
    
    def get_trades(self) -> List[TradeResult]:
        """Get list of all trades."""
        return self._trades.copy()
    
    def get_equity_curve(self) -> List[Tuple[datetime, Decimal]]:
        """Get equity curve data."""
        return self._equity_curve.copy()
    
    def _reset(self) -> None:
        """Reset backtest state."""
        self._position = None
        self._trades = []
        self._equity = self.config.starting_equity
        self._equity_curve = [(datetime.now(timezone.utc), self._equity)]
        self._filtered_signals = 0
        self.signal_engine.reset()
        self.edge_filter.reset()
    
    def _load_candles(
        self,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> List[Candle]:
        """Load candles from database."""
        return self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=timeframe,
            start_time=start_date,
            end_time=end_date,
        )
    
    def _find_htf_candle(
        self,
        ltf_timestamp: datetime,
        htf_candles: List[Candle],
        ltf_index: int,
    ) -> Optional[Candle]:
        """
        Find the HTF candle that contains the LTF timestamp.
        
        Returns the most recent closed HTF candle.
        """
        htf_minutes = parse_timeframe_minutes(self.config.htf_timeframe)
        
        for candle in reversed(htf_candles):
            candle_end = candle.timestamp + timedelta(minutes=htf_minutes)
            if candle.timestamp <= ltf_timestamp < candle_end:
                # Return previous candle (closed), not current
                idx = htf_candles.index(candle)
                if idx > 0:
                    return htf_candles[idx - 1]
        
        return None
    
    def _check_exit(self, candle: Candle) -> Optional[str]:
        """
        Check if position should be exited.
        
        Returns exit reason or None.
        """
        if not self._position:
            return None
        
        pos = self._position
        
        # Check SL/TP using candle high/low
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
        
        # Check time-based exit (edge filter)
        if pos.risk_amount > 0:
            # Calculate current unrealized PnL in R units
            if pos.side == "LONG":
                unrealized_pnl = (candle.close - pos.entry_price) * pos.quantity
            else:
                unrealized_pnl = (pos.entry_price - candle.close) * pos.quantity
            
            unrealized_pnl_r = float(unrealized_pnl / pos.risk_amount)
            
            should_time_exit, reason = self.edge_filter.check_time_exit(
                entry_time=pos.entry_time,
                current_time=candle.timestamp,
                current_pnl_r=unrealized_pnl_r,
            )
            
            if should_time_exit:
                return reason
        
        return None
    
    def _open_position(
        self,
        signal: Signal,
        candle: Candle,
        ltf_history: List[Candle],
    ) -> None:
        """Open a new position based on signal."""
        entry_price = candle.close
        
        # Calculate SL/TP
        sl, tp = self.signal_engine.calculate_sl_tp(
            entry_price=entry_price,
            bias=signal.bias,
            atr=signal.atr,
        )
        
        # Calculate position size
        stop_distance = abs(entry_price - sl)
        risk_amount = self._equity * self.config.risk_per_trade
        
        if stop_distance > 0:
            quantity = risk_amount / stop_distance
        else:
            quantity = Decimal("0")
            return
        
        # Create position
        self._position = Position(
            side="LONG" if signal.bias == Bias.LONG else "SHORT",
            entry_price=entry_price,
            entry_time=candle.timestamp,
            quantity=quantity,
            stop_loss=sl,
            take_profit=tp,
            risk_amount=risk_amount,
        )
        
        logger.debug(
            f"OPEN {self._position.side} @ {entry_price} | "
            f"SL: {sl} | TP: {tp} | Qty: {quantity:.4f}"
        )
    
    def _close_position(self, candle: Candle, reason: str) -> None:
        """Close current position."""
        if not self._position:
            return
        
        pos = self._position
        
        # Determine exit price based on reason
        if reason == "STOP_LOSS":
            exit_price = pos.stop_loss
        elif reason == "TAKE_PROFIT":
            exit_price = pos.take_profit
        elif reason.startswith("TIME_EXIT_BE"):
            # Time exit at break-even (entry price)
            exit_price = pos.entry_price
        else:
            exit_price = candle.close
        
        # Calculate PnL
        if pos.side == "LONG":
            pnl = (exit_price - pos.entry_price) * pos.quantity
        else:  # SHORT
            pnl = (pos.entry_price - exit_price) * pos.quantity
        
        pnl_percent = float(pnl / self._equity) if self._equity > 0 else 0
        
        # PnL in R units
        pnl_r = float(pnl / pos.risk_amount) if pos.risk_amount > 0 else 0
        
        # Duration
        duration = (candle.timestamp - pos.entry_time).total_seconds() / 3600
        
        # Create trade result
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
        
        # Record trade with edge filter (for loss streak tracking)
        self.edge_filter.record_trade(pnl_r)
        
        # Update equity
        self._equity += pnl
        
        logger.debug(
            f"CLOSE {pos.side} @ {exit_price} | "
            f"Reason: {reason} | PnL: {pnl:.2f} ({pnl_r:.2f}R)"
        )
        
        # Clear position
        self._position = None
