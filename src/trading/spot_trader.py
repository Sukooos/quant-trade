"""
Spot Paper Trading Bot

Spot trading specific:
- No leverage (1x)
- Long only (buy low, sell high)
- Actual coin ownership
- No shorting
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_DOWN
from typing import Optional, List, Dict
from pathlib import Path

from src.strategies.trend_follow_strategy import TrendFollowStrategy, TrendFollowConfig
from src.repositories.candle_repo import CandleRepository
from src.models.candle import Candle
from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class SpotConfig:
    """Spot trading configuration."""
    # Account
    starting_balance: Decimal = Decimal("100")  # USDT
    risk_per_trade: Decimal = Decimal("0.02")  # 2% of balance per trade
    max_drawdown_pct: float = 0.10  # 10%
    
    # Market
    symbol: str = "BTC/USDT:USDT"
    timeframe: str = "4h"
    min_order_usdt: Decimal = Decimal("5")  # Minimum $5 order
    
    # Fees (Bybit spot)
    maker_fee: Decimal = Decimal("0.001")  # 0.1%
    taker_fee: Decimal = Decimal("0.001")  # 0.1%
    slippage_pct: float = 0.001  # 0.1%
    
    # Strategy - Long only trend following
    strategy: TrendFollowConfig = field(default_factory=lambda: TrendFollowConfig(
        ema_fast=20,
        ema_slow=50,
        pullback_ema=8,
        sl_multiplier=1.3,
        tp_multiplier=2.5,
    ))
    
    # Limits
    max_trades: int = 50
    cooldown_candles: int = 3


@dataclass
class SpotPosition:
    """Open spot position (coins owned)."""
    id: str
    entry_price: Decimal
    entry_time: datetime
    quantity: Decimal  # BTC owned
    cost_basis: Decimal  # USDT spent
    stop_loss: Decimal
    take_profit: Decimal
    fees_paid: Decimal = Decimal("0")


@dataclass
class SpotTrade:
    """Completed spot trade."""
    id: str
    entry_price: Decimal
    exit_price: Decimal
    entry_time: str
    exit_time: str
    quantity: Decimal
    cost_basis: Decimal
    proceeds: Decimal
    pnl_gross: Decimal
    fees_total: Decimal
    pnl_net: Decimal
    pnl_percent: float
    exit_reason: str


class SpotPaperTrader:
    """
    Spot paper trading - Long only.
    """
    
    def __init__(self, config: SpotConfig = None):
        self.config = config or SpotConfig()
        self.strategy = TrendFollowStrategy(self.config.strategy)
        self.repo = CandleRepository()
        
        # State
        self._usdt_balance = self.config.starting_balance
        self._btc_balance = Decimal("0")
        self._position: Optional[SpotPosition] = None
        self._trades: List[SpotTrade] = []
        self._equity_curve: List[Dict] = []
        
        # Tracking
        self._peak_equity = self.config.starting_balance
        self._last_trade_idx = -999
        self._is_halted = False
        self._halt_reason = ""
        
        # File paths
        self._log_dir = Path("paper_trades")
        self._log_dir.mkdir(exist_ok=True)
    
    @property
    def has_position(self) -> bool:
        return self._position is not None
    
    def _get_equity(self, current_price: Decimal) -> Decimal:
        """Calculate total equity in USDT."""
        return self._usdt_balance + (self._btc_balance * current_price)
    
    @property
    def current_drawdown(self) -> float:
        if self._peak_equity == 0:
            return 0
        # Use last known equity
        if self._equity_curve:
            current = Decimal(str(self._equity_curve[-1]["equity"]))
            return float((self._peak_equity - current) / self._peak_equity)
        return 0
    
    def run(self, days: int = 30) -> Dict:
        """Run spot paper trading simulation."""
        logger.info("=" * 60)
        logger.info("SPOT PAPER TRADING")
        logger.info("=" * 60)
        logger.info(f"Balance: ${float(self.config.starting_balance):,.2f} USDT")
        logger.info(f"Risk/Trade: {float(self.config.risk_per_trade):.0%}")
        logger.info(f"Mode: LONG ONLY (Spot)")
        logger.info("=" * 60)
        
        self._reset()
        
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=days + 250)
        
        candles = self.repo.get_range(
            symbol=self.config.symbol,
            timeframe=self.config.timeframe,
            start_time=start_date,
            end_time=end_date,
        )
        
        if not candles:
            logger.error("No candle data")
            return {"error": "No data"}
        
        sim_start = end_date - timedelta(days=days)
        start_idx = 0
        for i, c in enumerate(candles):
            if c.timestamp >= sim_start:
                start_idx = max(i, 250)
                break
        
        logger.info(f"Simulating {len(candles) - start_idx} candles ({days} days)")
        
        for i in range(start_idx, len(candles)):
            if self._is_halted:
                break
            
            if len(self._trades) >= self.config.max_trades:
                logger.info(f"Max trades ({self.config.max_trades}) reached")
                break
            
            history = candles[:i+1]
            current = candles[i]
            
            self._process_candle(history, current, i)
        
        # Close remaining position at market
        if self.has_position and candles:
            self._close_position(candles[-1], "END_OF_SIM")
        
        return self._generate_summary()
    
    def _reset(self):
        self._usdt_balance = self.config.starting_balance
        self._btc_balance = Decimal("0")
        self._position = None
        self._trades = []
        self._equity_curve = []
        self._peak_equity = self.config.starting_balance
        self._last_trade_idx = -999
        self._is_halted = False
        self._halt_reason = ""
    
    def _process_candle(self, history: List[Candle], current: Candle, idx: int):
        """Process single candle."""
        current_equity = self._get_equity(current.close)
        
        # Check exit first
        if self.has_position:
            exit_reason = self._check_exit(current)
            if exit_reason:
                self._close_position(current, exit_reason)
        
        # Check drawdown halt
        dd = float((self._peak_equity - current_equity) / self._peak_equity) if self._peak_equity > 0 else 0
        if dd >= self.config.max_drawdown_pct:
            self._is_halted = True
            self._halt_reason = f"Max DD {dd:.1%} reached"
            logger.warning(f"HALT: {self._halt_reason}")
            return
        
        # Check cooldown
        if idx - self._last_trade_idx < self.config.cooldown_candles:
            return
        
        # Use validated trend-following strategy - LONG only for spot
        if not self.has_position:
            signal = self.strategy.generate_signal(history, idx)
            if signal and signal["side"] == "LONG":  # Only take LONG signals
                self._open_position(signal, current, idx)
        
        # Record equity
        self._equity_curve.append({
            "timestamp": current.timestamp.isoformat(),
            "equity": float(current_equity),
            "usdt": float(self._usdt_balance),
            "btc": float(self._btc_balance),
            "btc_price": float(current.close),
        })
        
        # Update peak
        if current_equity > self._peak_equity:
            self._peak_equity = current_equity
    
    def _check_exit(self, candle: Candle) -> Optional[str]:
        if not self._position:
            return None
        
        pos = self._position
        
        # For LONG: SL hit when price drops, TP hit when price rises
        if candle.low <= pos.stop_loss:
            return "SL"
        if candle.high >= pos.take_profit:
            return "TP"
        
        return None
    
    def _apply_slippage(self, price: Decimal, is_buy: bool) -> Decimal:
        """Apply slippage - worse price for us."""
        slippage = price * Decimal(str(self.config.slippage_pct))
        if is_buy:
            return price + slippage  # Pay more when buying
        else:
            return price - slippage  # Get less when selling
    
    def _should_buy_dip(self, history: List[Candle], current: Candle) -> bool:
        """
        Simple dip-buying logic: buy when price is oversold.
        Uses Z-score to detect dips.
        """
        if len(history) < 50:
            return False
        
        # Calculate Z-score
        closes = [float(c.close) for c in history[-50:]]
        mean = sum(closes) / len(closes)
        variance = sum((x - mean) ** 2 for x in closes) / len(closes)
        std = variance ** 0.5
        
        if std == 0:
            return False
        
        zscore = (float(current.close) - mean) / std
        
        # Buy when oversold (Z-score < -1.5)
        if zscore < -1.5:
            logger.debug(f"DIP DETECTED: Z-score = {zscore:.2f}")
            return True
        
        return False
    
    def _open_position_dip(self, current: Candle, idx: int):
        """Open spot position on dip."""
        from src.engines.signal_engine import calculate_atr
        
        raw_price = current.close
        entry_price = self._apply_slippage(raw_price, is_buy=True)
        
        # Get recent candles for ATR
        # Use a fixed ATR estimate based on recent volatility
        atr = raw_price * Decimal("0.02")  # Approximate 2% ATR
        
        # Calculate SL/TP
        sl = entry_price * Decimal("0.95")  # 5% SL
        tp = entry_price * Decimal("1.08")  # 8% TP (R:R = 1.6)
        
        # Position sizing - spend X% of USDT balance
        spend_usdt = self._usdt_balance * self.config.risk_per_trade
        
        # Check minimum order
        if spend_usdt < self.config.min_order_usdt:
            logger.debug(f"Order ${float(spend_usdt):.2f} below min")
            return
        
        # Calculate BTC quantity
        quantity = (spend_usdt / entry_price).quantize(Decimal("0.00001"), ROUND_DOWN)
        actual_cost = quantity * entry_price
        
        # Calculate fee
        fee = actual_cost * self.config.taker_fee
        total_cost = actual_cost + fee
        
        if total_cost > self._usdt_balance:
            logger.warning("Insufficient USDT balance")
            return
        
        # Execute buy
        self._usdt_balance -= total_cost
        self._btc_balance += quantity
        
        trade_id = f"SPOT_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self._trades):03d}"
        
        self._position = SpotPosition(
            id=trade_id,
            entry_price=entry_price,
            entry_time=current.timestamp,
            quantity=quantity,
            cost_basis=actual_cost,
            stop_loss=sl,
            take_profit=tp,
            fees_paid=fee,
        )
        
        self._last_trade_idx = idx
        
        logger.info(
            f"BUY DIP {float(quantity):.5f} BTC @ ${float(entry_price):,.2f} | "
            f"Cost: ${float(total_cost):.2f} | SL: ${float(sl):,.0f} | TP: ${float(tp):,.0f}"
        )

    def _open_position(self, signal: dict, candle: Candle, idx: int):
        """Buy BTC with USDT."""
        raw_price = candle.close
        entry_price = self._apply_slippage(raw_price, is_buy=True)
        atr = signal["atr"]
        
        # Calculate SL/TP
        sl, tp = self.strategy.calculate_sl_tp(entry_price, "LONG", atr)
        
        # Position sizing - spend X% of USDT balance
        spend_usdt = self._usdt_balance * self.config.risk_per_trade
        
        # Check minimum order
        if spend_usdt < self.config.min_order_usdt:
            logger.debug(f"Order ${float(spend_usdt):.2f} below min ${float(self.config.min_order_usdt)}")
            return
        
        # Calculate BTC quantity
        quantity = (spend_usdt / entry_price).quantize(Decimal("0.00001"), ROUND_DOWN)
        actual_cost = quantity * entry_price
        
        # Calculate fee
        fee = actual_cost * self.config.taker_fee
        total_cost = actual_cost + fee
        
        if total_cost > self._usdt_balance:
            logger.warning("Insufficient USDT balance")
            return
        
        # Execute buy
        self._usdt_balance -= total_cost
        self._btc_balance += quantity
        
        trade_id = f"SPOT_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self._trades):03d}"
        
        self._position = SpotPosition(
            id=trade_id,
            entry_price=entry_price,
            entry_time=candle.timestamp,
            quantity=quantity,
            cost_basis=actual_cost,
            stop_loss=sl,
            take_profit=tp,
            fees_paid=fee,
        )
        
        self._last_trade_idx = idx
        
        logger.info(
            f"BUY {float(quantity):.5f} BTC @ ${float(entry_price):,.2f} | "
            f"Cost: ${float(total_cost):.2f} | SL: ${float(sl):,.0f} | TP: ${float(tp):,.0f}"
        )
    
    def _close_position(self, candle: Candle, reason: str):
        """Sell BTC for USDT."""
        if not self._position:
            return
        
        pos = self._position
        
        # Determine exit price
        if reason == "SL":
            raw_exit = pos.stop_loss
        elif reason == "TP":
            raw_exit = pos.take_profit
        else:
            raw_exit = candle.close
        
        exit_price = self._apply_slippage(raw_exit, is_buy=False)
        
        # Calculate proceeds
        proceeds = pos.quantity * exit_price
        exit_fee = proceeds * self.config.taker_fee
        net_proceeds = proceeds - exit_fee
        
        # Execute sell
        self._btc_balance -= pos.quantity
        self._usdt_balance += net_proceeds
        
        # Calculate PnL
        total_fees = pos.fees_paid + exit_fee
        pnl_gross = proceeds - pos.cost_basis
        pnl_net = net_proceeds - pos.cost_basis - pos.fees_paid
        pnl_pct = float(pnl_net / pos.cost_basis) * 100 if pos.cost_basis > 0 else 0
        
        trade = SpotTrade(
            id=pos.id,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            entry_time=pos.entry_time.isoformat(),
            exit_time=candle.timestamp.isoformat(),
            quantity=pos.quantity,
            cost_basis=pos.cost_basis,
            proceeds=proceeds,
            pnl_gross=pnl_gross,
            fees_total=total_fees,
            pnl_net=pnl_net,
            pnl_percent=pnl_pct,
            exit_reason=reason,
        )
        
        self._trades.append(trade)
        
        status = "WIN" if pnl_net > 0 else "LOSS"
        logger.info(
            f"SELL {float(pos.quantity):.5f} BTC @ ${float(exit_price):,.2f} | "
            f"{reason} | PnL: ${float(pnl_net):+.2f} ({pnl_pct:+.1f}%) | {status}"
        )
        
        self._position = None
    
    def _generate_summary(self) -> Dict:
        """Generate summary report."""
        if not self._trades:
            return {"error": "No trades"}
        
        total_pnl = sum(t.pnl_net for t in self._trades)
        total_fees = sum(t.fees_total for t in self._trades)
        
        wins = [t for t in self._trades if t.pnl_net > 0]
        losses = [t for t in self._trades if t.pnl_net <= 0]
        
        win_rate = len(wins) / len(self._trades) if self._trades else 0
        
        avg_win_pct = sum(t.pnl_percent for t in wins) / len(wins) if wins else 0
        avg_loss_pct = sum(t.pnl_percent for t in losses) / len(losses) if losses else 0
        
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
        
        # Final equity
        final_equity = Decimal(str(self._equity_curve[-1]["equity"])) if self._equity_curve else self._usdt_balance
        total_return = float((final_equity - self.config.starting_balance) / self.config.starting_balance) * 100
        
        summary = {
            "start_balance": float(self.config.starting_balance),
            "end_balance": float(final_equity),
            "total_pnl": float(total_pnl),
            "total_return_pct": total_return,
            "total_trades": len(self._trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": win_rate,
            "avg_win_pct": avg_win_pct,
            "avg_loss_pct": avg_loss_pct,
            "max_drawdown": float(max_dd),
            "max_drawdown_pct": max_dd_pct,
            "total_fees": float(total_fees),
            "halted": self._is_halted,
            "halt_reason": self._halt_reason,
        }
        
        self._save_report(summary)
        
        return summary
    
    def _save_report(self, summary: Dict):
        """Save trade log."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        trades_data = []
        for t in self._trades:
            trades_data.append({
                "id": t.id,
                "entry_price": float(t.entry_price),
                "exit_price": float(t.exit_price),
                "entry_time": t.entry_time,
                "exit_time": t.exit_time,
                "quantity": float(t.quantity),
                "cost_basis": float(t.cost_basis),
                "proceeds": float(t.proceeds),
                "pnl_net": float(t.pnl_net),
                "pnl_pct": t.pnl_percent,
                "fees": float(t.fees_total),
                "exit_reason": t.exit_reason,
            })
        
        with open(self._log_dir / f"spot_{timestamp}_trades.json", "w") as f:
            json.dump(trades_data, f, indent=2)
        
        with open(self._log_dir / f"spot_{timestamp}_summary.json", "w") as f:
            json.dump(summary, f, indent=2)
        
        logger.info(f"Report saved: {self._log_dir}/spot_{timestamp}_*")
