"""
Paper Trading Bot

Live-like paper trading with:
- Real exchange fees (simulated)
- Slippage simulation
- Position sizing as per rules
- Trade logging and tracking
"""

import asyncio
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_DOWN
from typing import Optional, List, Dict
from pathlib import Path

from src.strategies.trend_follow_strategy import TrendFollowStrategy, TrendFollowConfig
from src.collectors.candle_collector import CandleCollector
from src.repositories.candle_repo import CandleRepository
from src.engines.signal_engine import calculate_atr
from src.models.candle import Candle
from src.config import load_config
from src.utils.logger import get_logger, setup_logging


logger = get_logger(__name__)


@dataclass
class PaperConfig:
    """Paper trading configuration."""
    # Account
    starting_balance: Decimal = Decimal("2000")
    risk_per_trade: Decimal = Decimal("0.0025")  # 0.25%
    max_drawdown_pct: float = 0.05  # 5%
    leverage: int = 10  # Futures leverage
    
    # Market
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    min_quantity: Decimal = Decimal("0.0001")  # Minimum BTC (Bybit perpetual min)
    
    # Fees & Slippage (Bybit-like)
    maker_fee: Decimal = Decimal("0.0001")  # 0.01%
    taker_fee: Decimal = Decimal("0.0006")  # 0.06%
    slippage_pct: float = 0.0005  # 0.05% slippage
    
    # Strategy
    strategy: TrendFollowConfig = field(default_factory=lambda: TrendFollowConfig(
        ema_fast=20,
        ema_slow=50,
        pullback_ema=8,
        sl_multiplier=1.3,
        tp_multiplier=2.5,
    ))
    
    # Limits
    max_trades: int = 50
    max_days: int = 30
    cooldown_candles: int = 3


@dataclass
class PaperPosition:
    """Open paper position."""
    id: str
    side: str
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal
    fees_paid: Decimal = Decimal("0")


@dataclass
class PaperTrade:
    """Completed paper trade."""
    id: str
    side: str
    entry_price: Decimal
    exit_price: Decimal
    entry_time: str
    exit_time: str
    quantity: Decimal
    pnl_gross: Decimal
    fees_total: Decimal
    pnl_net: Decimal
    pnl_r: float
    exit_reason: str
    slippage: Decimal


class PaperTrader:
    """
    Paper trading bot with realistic simulation.
    """
    
    def __init__(self, config: PaperConfig = None):
        self.config = config or PaperConfig()
        self.strategy = TrendFollowStrategy(self.config.strategy)
        self.repo = CandleRepository()
        
        # State
        self._balance = self.config.starting_balance
        self._equity = self.config.starting_balance
        self._peak_equity = self.config.starting_balance
        self._position: Optional[PaperPosition] = None
        self._trades: List[PaperTrade] = []
        self._equity_curve: List[Dict] = []
        
        # Tracking
        self._last_trade_idx = -999
        self._start_time: Optional[datetime] = None
        self._is_halted = False
        self._halt_reason = ""
        
        # File paths
        self._log_dir = Path("paper_trades")
        self._log_dir.mkdir(exist_ok=True)
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    @property
    def current_drawdown(self) -> float:
        if self._peak_equity == 0:
            return 0
        return float((self._peak_equity - self._equity) / self._peak_equity)
    
    def run(self, days: int = 30) -> Dict:
        """
        Run paper trading simulation on historical data.
        Returns summary metrics.
        """
        logger.info("=" * 60)
        logger.info("PAPER TRADING SIMULATION")
        logger.info("=" * 60)
        logger.info(f"Balance: ${float(self.config.starting_balance):,.0f}")
        logger.info(f"Risk/Trade: {float(self.config.risk_per_trade):.2%}")
        logger.info(f"Max DD: {self.config.max_drawdown_pct:.1%}")
        logger.info("=" * 60)
        
        self._reset()
        
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=days + 250)  # Extra for indicator warmup
        
        candles = self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            start_time=start_date,
            end_time=end_date,
        )
        
        if not candles:
            logger.error("No candle data")
            return {}
        
        # Find start index (days before end)
        sim_start = end_date - timedelta(days=days)
        start_idx = 0
        for i, c in enumerate(candles):
            if c.timestamp >= sim_start:
                start_idx = max(i, 250)  # At least 250 for warmup
                break
        
        logger.info(f"Simulating {len(candles) - start_idx} candles ({days} days)")
        self._start_time = candles[start_idx].timestamp
        
        for i in range(start_idx, len(candles)):
            if self._is_halted:
                break
            
            if len(self._trades) >= self.config.max_trades:
                logger.info(f"Max trades ({self.config.max_trades}) reached")
                break
            
            history = candles[:i+1]
            current = candles[i]
            
            self._process_candle(history, current, i)
        
        # Close remaining position
        if self.has_position and candles:
            self._close_position(candles[-1], "END_OF_SIM")
        
        return self._generate_summary()
    
    def _reset(self):
        self._balance = self.config.starting_balance
        self._equity = self.config.starting_balance
        self._peak_equity = self.config.starting_balance
        self._position = None
        self._trades = []
        self._equity_curve = []
        self._last_trade_idx = -999
        self._is_halted = False
        self._halt_reason = ""
    
    def _process_candle(self, history: List[Candle], current: Candle, idx: int):
        """Process a single candle."""
        # Check exit first
        if self.has_position:
            exit_reason = self._check_exit(current)
            if exit_reason:
                self._close_position(current, exit_reason)
        
        # Check drawdown halt
        if self.current_drawdown >= self.config.max_drawdown_pct:
            self._is_halted = True
            self._halt_reason = f"Max DD {self.current_drawdown:.1%} reached"
            logger.warning(f"HALT: {self._halt_reason}")
            return
        
        # Check cooldown
        if idx - self._last_trade_idx < self.config.cooldown_candles:
            return
        
        # Generate signal
        if not self.has_position:
            signal = self.strategy.generate_signal(history, idx)
            if signal:
                self._open_position(signal, current, idx)
        
        # Record equity
        self._equity_curve.append({
            "timestamp": current.timestamp.isoformat(),
            "equity": float(self._equity),
            "balance": float(self._balance),
        })
        
        # Update peak
        if self._equity > self._peak_equity:
            self._peak_equity = self._equity
    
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
    
    def _apply_slippage(self, price: Decimal, side: str, is_entry: bool) -> Decimal:
        """Apply slippage to price."""
        slippage = price * Decimal(str(self.config.slippage_pct))
        
        if is_entry:
            # Entry: worse price
            return price + slippage if side == "LONG" else price - slippage
        else:
            # Exit: worse price
            return price - slippage if side == "LONG" else price + slippage
    
    def _calculate_fee(self, notional: Decimal, is_taker: bool = True) -> Decimal:
        """Calculate trading fee."""
        fee_rate = self.config.taker_fee if is_taker else self.config.maker_fee
        return notional * fee_rate
    
    def _open_position(self, signal: dict, candle: Candle, idx: int):
        """Open paper position with fees and slippage."""
        side = signal["side"]
        atr = signal["atr"]
        
        # Apply slippage to entry
        raw_entry = candle.close
        entry_price = self._apply_slippage(raw_entry, side, is_entry=True)
        slippage_cost = abs(entry_price - raw_entry)
        
        # Calculate SL/TP
        sl, tp = self.strategy.calculate_sl_tp(entry_price, side, atr)
        
        # Position sizing based on risk
        stop_distance = abs(entry_price - sl)
        risk_amount = self._balance * self.config.risk_per_trade
        
        if stop_distance <= 0:
            return
        
        # Calculate quantity based on risk
        quantity = (risk_amount / stop_distance).quantize(Decimal("0.0001"), ROUND_DOWN)
        
        # Check minimum quantity
        if quantity < self.config.min_quantity:
            logger.debug(f"Quantity {quantity} below minimum {self.config.min_quantity}, skipping")
            return
        
        # Calculate entry fee and margin
        notional = quantity * entry_price
        entry_fee = self._calculate_fee(notional)
        
        # Required margin based on leverage
        required_margin = notional / Decimal(str(self.config.leverage))
        
        if required_margin + entry_fee > self._balance:
            logger.warning(f"Insufficient margin: need ${float(required_margin):.2f}, have ${float(self._balance):.2f}")
            return
        
        trade_id = f"PT_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self._trades):03d}"
        
        self._position = PaperPosition(
            id=trade_id,
            side=side,
            entry_price=entry_price,
            entry_time=candle.timestamp,
            quantity=quantity,
            stop_loss=sl,
            take_profit=tp,
            risk_amount=risk_amount,
            fees_paid=entry_fee,
        )
        
        self._last_trade_idx = idx
        
        logger.info(
            f"OPEN {side} | Entry: {float(entry_price):.2f} | "
            f"Qty: {float(quantity):.4f} | SL: {float(sl):.2f} | TP: {float(tp):.2f} | "
            f"Fee: ${float(entry_fee):.2f}"
        )
    
    def _close_position(self, candle: Candle, reason: str):
        """Close paper position with fees and slippage."""
        if not self._position:
            return
        
        pos = self._position
        
        # Determine raw exit price
        if reason == "SL":
            raw_exit = pos.stop_loss
        elif reason == "TP":
            raw_exit = pos.take_profit
        else:
            raw_exit = candle.close
        
        # Apply slippage
        exit_price = self._apply_slippage(raw_exit, pos.side, is_entry=False)
        slippage_price_diff = abs(exit_price - raw_exit)
        slippage_cost = slippage_price_diff * pos.quantity  # Dollar cost
        
        # Calculate exit fee
        notional = pos.quantity * exit_price
        exit_fee = self._calculate_fee(notional)
        total_fees = pos.fees_paid + exit_fee
        
        # Calculate PnL
        if pos.side == "LONG":
            pnl_gross = (exit_price - pos.entry_price) * pos.quantity
        else:
            pnl_gross = (pos.entry_price - exit_price) * pos.quantity
        
        pnl_net = pnl_gross - total_fees
        pnl_r = float(pnl_net / pos.risk_amount) if pos.risk_amount > 0 else 0
        
        # Update balance
        self._balance += pnl_net
        self._equity = self._balance
        
        trade = PaperTrade(
            id=pos.id,
            side=pos.side,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            entry_time=pos.entry_time.isoformat(),
            exit_time=candle.timestamp.isoformat(),
            quantity=pos.quantity,
            pnl_gross=pnl_gross,
            fees_total=total_fees,
            pnl_net=pnl_net,
            pnl_r=pnl_r,
            exit_reason=reason,
            slippage=slippage_cost,  # Now in dollars
        )
        
        self._trades.append(trade)
        
        status = "WIN" if pnl_net > 0 else "LOSS"
        logger.info(
            f"CLOSE {pos.side} | {reason} | Exit: {float(exit_price):.2f} | "
            f"PnL: ${float(pnl_net):.2f} ({pnl_r:.2f}R) | {status} | "
            f"Fees: ${float(total_fees):.2f}"
        )
        
        self._position = None
    
    def _generate_summary(self) -> Dict:
        """Generate summary report."""
        if not self._trades:
            return {"error": "No trades"}
        
        total_pnl = sum(t.pnl_net for t in self._trades)
        total_fees = sum(t.fees_total for t in self._trades)
        total_slippage = sum(t.slippage for t in self._trades)
        
        wins = [t for t in self._trades if t.pnl_net > 0]
        losses = [t for t in self._trades if t.pnl_net <= 0]
        
        win_rate = len(wins) / len(self._trades) if self._trades else 0
        
        avg_win = sum(t.pnl_net for t in wins) / len(wins) if wins else Decimal("0")
        avg_loss = sum(t.pnl_net for t in losses) / len(losses) if losses else Decimal("0")
        
        expectancy = sum(t.pnl_r for t in self._trades) / len(self._trades) if self._trades else 0
        
        # Max drawdown
        peak = self.config.starting_balance
        max_dd = Decimal("0")
        for eq in self._equity_curve:
            current = Decimal(str(eq["equity"]))
            if current > peak:
                peak = current
            dd = peak - current
            if dd > max_dd:
                max_dd = dd
        
        max_dd_pct = float(max_dd / self.config.starting_balance)
        
        summary = {
            "start_balance": float(self.config.starting_balance),
            "end_balance": float(self._balance),
            "total_pnl": float(total_pnl),
            "total_pnl_pct": float(total_pnl / self.config.starting_balance) * 100,
            "total_trades": len(self._trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": win_rate,
            "avg_win": float(avg_win),
            "avg_loss": float(avg_loss),
            "expectancy_r": expectancy,
            "max_drawdown": float(max_dd),
            "max_drawdown_pct": max_dd_pct,
            "total_fees": float(total_fees),
            "total_slippage": float(total_slippage),
            "halted": self._is_halted,
            "halt_reason": self._halt_reason,
        }
        
        # Save report
        self._save_report(summary)
        
        return summary
    
    def _save_report(self, summary: Dict):
        """Save trade log and summary."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Trades log
        trades_data = []
        for t in self._trades:
            trades_data.append({
                "id": t.id,
                "side": t.side,
                "entry_price": float(t.entry_price),
                "exit_price": float(t.exit_price),
                "entry_time": t.entry_time,
                "exit_time": t.exit_time,
                "quantity": float(t.quantity),
                "pnl_gross": float(t.pnl_gross),
                "pnl_net": float(t.pnl_net),
                "pnl_r": t.pnl_r,
                "fees": float(t.fees_total),
                "slippage": float(t.slippage),
                "exit_reason": t.exit_reason,
            })
        
        with open(self._log_dir / f"paper_{timestamp}_trades.json", "w") as f:
            json.dump(trades_data, f, indent=2)
        
        # Summary
        with open(self._log_dir / f"paper_{timestamp}_summary.json", "w") as f:
            json.dump(summary, f, indent=2)
        
        # Equity curve
        with open(self._log_dir / f"paper_{timestamp}_equity.json", "w") as f:
            json.dump(self._equity_curve, f, indent=2)
        
        logger.info(f"Report saved to: {self._log_dir}/paper_{timestamp}_*")
