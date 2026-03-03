"""
Runtime Risk Manager

Real-time risk enforcement with:
- Pre-trade validation
- Auto-halt on breach
- Exposure tracking
- State persistence
- Alert notifications
"""

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional, Dict, Callable, List
from enum import Enum

from src.utils.logger import get_logger


logger = get_logger(__name__)


class RiskLevel(str, Enum):
    NORMAL = "NORMAL"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    HALTED = "HALTED"


@dataclass
class RuntimeState:
    """Persistent runtime state."""
    # Identity
    last_updated: str
    
    # Account
    starting_balance: float
    current_balance: float
    
    # P&L
    daily_pnl: float = 0.0
    total_pnl: float = 0.0
    
    # Exposure
    open_positions: int = 0
    open_exposure_usd: float = 0.0
    max_exposure_usd: float = 0.0
    
    # Drawdown
    peak_balance: float = 0.0
    current_drawdown_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    
    # Counters
    total_trades: int = 0
    daily_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    
    # Status
    is_halted: bool = False
    halt_reason: str = ""
    risk_level: str = "NORMAL"
    consecutive_losses: int = 0
    consecutive_api_errors: int = 0
    
    # Daily reset
    last_daily_reset: str = ""


@dataclass
class RiskLimits:
    """Risk limit configuration."""
    max_daily_loss_pct: float = 0.05  # 5%
    max_total_drawdown_pct: float = 0.10  # 10%
    max_exposure_pct: float = 0.20  # 20% of balance in open positions
    max_daily_trades: int = 10
    max_consecutive_losses: int = 5
    max_api_errors: int = 3
    max_position_size_pct: float = 0.10  # 10% per trade
    min_balance: float = 50.0  # Minimum $50 to continue


class RuntimeRiskManager:
    """
    Runtime risk enforcement.
    
    Features:
    - Pre-trade validation
    - Auto-halt on breach
    - Exposure monitoring
    - State persistence
    - Alert callbacks
    """
    
    def __init__(
        self,
        limits: RiskLimits = None,
        state_file: str = "risk_state.json",
        alert_callback: Optional[Callable[[str, str], None]] = None,
    ):
        self.limits = limits or RiskLimits()
        self._state_file = Path(state_file)
        self._alert_callback = alert_callback
        
        self._state: Optional[RuntimeState] = None
        self._positions: Dict[str, dict] = {}  # id -> position details
        
        self._load_state()
    
    # ==================== STATE MANAGEMENT ====================
    
    def _load_state(self) -> None:
        """Load persisted state."""
        if self._state_file.exists():
            try:
                with open(self._state_file) as f:
                    data = json.load(f)
                self._state = RuntimeState(**data)
                logger.info(f"Loaded risk state from {self._state_file}")
                
                # Check if daily reset needed
                self._check_daily_reset()
            except Exception as e:
                logger.warning(f"Failed to load state: {e}")
                self._state = None
    
    def _save_state(self) -> None:
        """Persist current state."""
        if self._state is None:
            return
        
        self._state.last_updated = datetime.now(timezone.utc).isoformat()
        
        with open(self._state_file, "w") as f:
            json.dump(asdict(self._state), f, indent=2)
    
    def initialize(self, starting_balance: float) -> None:
        """Initialize or reset runtime state."""
        today = date.today().isoformat()
        
        self._state = RuntimeState(
            last_updated=datetime.now(timezone.utc).isoformat(),
            starting_balance=starting_balance,
            current_balance=starting_balance,
            peak_balance=starting_balance,
            last_daily_reset=today,
        )
        
        self._save_state()
        logger.info(f"Risk manager initialized. Balance: ${starting_balance:.2f}")
    
    def _check_daily_reset(self) -> None:
        """Reset daily counters at new day."""
        if self._state is None:
            return
        
        today = date.today().isoformat()
        
        if self._state.last_daily_reset != today:
            logger.info(f"Daily reset: {self._state.last_daily_reset} -> {today}")
            
            self._state.daily_pnl = 0.0
            self._state.daily_trades = 0
            self._state.last_daily_reset = today
            
            # Clear halt if it was daily loss
            if "daily" in self._state.halt_reason.lower():
                self._state.is_halted = False
                self._state.halt_reason = ""
                self._state.risk_level = RiskLevel.NORMAL.value
                logger.info("Halt cleared after daily reset")
            
            self._save_state()
    
    # ==================== PRE-TRADE VALIDATION ====================
    
    def validate_trade(
        self,
        side: str,
        quantity: float,
        entry_price: float,
        stop_loss: float,
    ) -> tuple[bool, str]:
        """
        Validate a trade before execution.
        
        Returns:
            (is_valid, reason)
        """
        if self._state is None:
            return False, "Risk manager not initialized"
        
        if self._state.is_halted:
            return False, f"System halted: {self._state.halt_reason}"
        
        # Check 1: Minimum balance
        if self._state.current_balance < self.limits.min_balance:
            self._halt(f"Balance ${self._state.current_balance:.2f} below minimum ${self.limits.min_balance}")
            return False, "Insufficient balance"
        
        # Check 2: Daily trade limit
        if self._state.daily_trades >= self.limits.max_daily_trades:
            return False, f"Daily trade limit ({self.limits.max_daily_trades}) reached"
        
        # Check 3: Consecutive losses
        if self._state.consecutive_losses >= self.limits.max_consecutive_losses:
            self._halt(f"Consecutive losses: {self._state.consecutive_losses}")
            return False, "Max consecutive losses reached"
        
        # Check 4: Position size
        notional = quantity * entry_price
        max_position = self._state.current_balance * self.limits.max_position_size_pct
        
        if notional > max_position:
            return False, f"Position ${notional:.0f} exceeds max ${max_position:.0f}"
        
        # Check 5: Exposure limit
        new_exposure = self._state.open_exposure_usd + notional
        max_exposure = self._state.current_balance * self.limits.max_exposure_pct
        
        if new_exposure > max_exposure:
            return False, f"Exposure ${new_exposure:.0f} would exceed max ${max_exposure:.0f}"
        
        # Check 6: Drawdown limit
        if self._state.current_drawdown_pct >= self.limits.max_total_drawdown_pct:
            self._halt(f"Max drawdown {self._state.current_drawdown_pct:.1%} reached")
            return False, "Max drawdown reached"
        
        return True, "OK"
    
    # ==================== EXPOSURE TRACKING ====================
    
    def register_position(
        self,
        position_id: str,
        side: str,
        quantity: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
    ) -> None:
        """Register a new open position."""
        if self._state is None:
            return
        
        notional = quantity * entry_price
        risk = abs(entry_price - stop_loss) * quantity
        
        self._positions[position_id] = {
            "id": position_id,
            "side": side,
            "quantity": quantity,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "notional": notional,
            "risk": risk,
            "opened_at": datetime.now(timezone.utc).isoformat(),
        }
        
        # Update state
        self._state.open_positions = len(self._positions)
        self._state.open_exposure_usd = sum(p["notional"] for p in self._positions.values())
        
        if self._state.open_exposure_usd > self._state.max_exposure_usd:
            self._state.max_exposure_usd = self._state.open_exposure_usd
        
        self._state.daily_trades += 1
        self._state.total_trades += 1
        
        self._update_risk_level()
        self._save_state()
        
        logger.info(
            f"Position registered: {position_id} | Exposure: ${self._state.open_exposure_usd:.2f}"
        )
    
    def close_position(
        self,
        position_id: str,
        exit_price: float,
        pnl: float,
    ) -> None:
        """Close a position and update P&L."""
        if self._state is None:
            return
        
        if position_id not in self._positions:
            logger.warning(f"Position {position_id} not found")
            return
        
        pos = self._positions.pop(position_id)
        
        # Update balance
        self._state.current_balance += pnl
        self._state.daily_pnl += pnl
        self._state.total_pnl += pnl
        
        # Update peak / drawdown
        if self._state.current_balance > self._state.peak_balance:
            self._state.peak_balance = self._state.current_balance
        
        dd = (self._state.peak_balance - self._state.current_balance) / self._state.peak_balance
        self._state.current_drawdown_pct = dd
        
        if dd > self._state.max_drawdown_pct:
            self._state.max_drawdown_pct = dd
        
        # Update win/loss tracking
        if pnl > 0:
            self._state.winning_trades += 1
            self._state.consecutive_losses = 0
        else:
            self._state.losing_trades += 1
            self._state.consecutive_losses += 1
        
        # Update exposure
        self._state.open_positions = len(self._positions)
        self._state.open_exposure_usd = sum(p["notional"] for p in self._positions.values())
        
        self._update_risk_level()
        self._check_limits()
        self._save_state()
        
        status = "WIN" if pnl > 0 else "LOSS"
        logger.info(
            f"Position closed: {position_id} | {status} | PnL: ${pnl:+.2f} | "
            f"Balance: ${self._state.current_balance:.2f}"
        )
    
    # ==================== LIMIT ENFORCEMENT ====================
    
    def _check_limits(self) -> None:
        """Check all limits and halt if breached."""
        if self._state is None:
            return
        
        # Daily loss
        if self._state.starting_balance > 0:
            daily_loss_pct = -self._state.daily_pnl / self._state.starting_balance
            if daily_loss_pct >= self.limits.max_daily_loss_pct:
                self._halt(f"Daily loss limit: {daily_loss_pct:.1%}")
                return
        
        # Total drawdown
        if self._state.current_drawdown_pct >= self.limits.max_total_drawdown_pct:
            self._halt(f"Max drawdown: {self._state.current_drawdown_pct:.1%}")
            return
        
        # Consecutive losses
        if self._state.consecutive_losses >= self.limits.max_consecutive_losses:
            self._halt(f"Consecutive losses: {self._state.consecutive_losses}")
            return
        
        # Minimum balance
        if self._state.current_balance < self.limits.min_balance:
            self._halt(f"Balance below minimum: ${self._state.current_balance:.2f}")
            return
    
    def _update_risk_level(self) -> None:
        """Update risk level based on current state."""
        if self._state is None:
            return
        
        if self._state.is_halted:
            self._state.risk_level = RiskLevel.HALTED.value
            return
        
        # Calculate warning thresholds
        daily_loss_pct = -self._state.daily_pnl / self._state.starting_balance if self._state.starting_balance > 0 else 0
        
        if (
            daily_loss_pct >= self.limits.max_daily_loss_pct * 0.8 or
            self._state.current_drawdown_pct >= self.limits.max_total_drawdown_pct * 0.8 or
            self._state.consecutive_losses >= self.limits.max_consecutive_losses - 1
        ):
            self._state.risk_level = RiskLevel.CRITICAL.value
        elif (
            daily_loss_pct >= self.limits.max_daily_loss_pct * 0.5 or
            self._state.current_drawdown_pct >= self.limits.max_total_drawdown_pct * 0.5 or
            self._state.consecutive_losses >= 3
        ):
            self._state.risk_level = RiskLevel.WARNING.value
        else:
            self._state.risk_level = RiskLevel.NORMAL.value
    
    # ==================== HALT MANAGEMENT ====================
    
    def _halt(self, reason: str) -> None:
        """Halt the system."""
        if self._state is None:
            return
        
        self._state.is_halted = True
        self._state.halt_reason = reason
        self._state.risk_level = RiskLevel.HALTED.value
        
        self._save_state()
        
        logger.error(f"!!! SYSTEM HALTED: {reason} !!!")
        
        # Send alert
        if self._alert_callback:
            self._alert_callback("HALT", reason)
    
    def manual_halt(self, reason: str = "Manual halt") -> None:
        """Manually halt the system."""
        self._halt(reason)
    
    def resume(self) -> bool:
        """Resume from halt (manual only)."""
        if self._state is None:
            return False
        
        self._state.is_halted = False
        self._state.halt_reason = ""
        self._state.consecutive_api_errors = 0
        
        self._update_risk_level()
        self._save_state()
        
        logger.info("System resumed")
        return True
    
    # ==================== API ERROR TRACKING ====================
    
    def record_api_error(self) -> None:
        """Record API error."""
        if self._state is None:
            return
        
        self._state.consecutive_api_errors += 1
        
        if self._state.consecutive_api_errors >= self.limits.max_api_errors:
            self._halt(f"API errors: {self._state.consecutive_api_errors} consecutive")
        
        self._save_state()
    
    def clear_api_errors(self) -> None:
        """Clear API error counter."""
        if self._state is not None:
            self._state.consecutive_api_errors = 0
    
    # ==================== STATUS ====================
    
    @property
    def is_halted(self) -> bool:
        return self._state is not None and self._state.is_halted
    
    @property
    def can_trade(self) -> bool:
        return self._state is not None and not self._state.is_halted
    
    def get_status(self) -> dict:
        """Get current status summary."""
        if self._state is None:
            return {"status": "NOT_INITIALIZED"}
        
        return {
            "status": self._state.risk_level,
            "is_halted": self._state.is_halted,
            "halt_reason": self._state.halt_reason,
            "balance": f"${self._state.current_balance:.2f}",
            "daily_pnl": f"${self._state.daily_pnl:+.2f}",
            "total_pnl": f"${self._state.total_pnl:+.2f}",
            "drawdown": f"{self._state.current_drawdown_pct:.1%}",
            "open_positions": self._state.open_positions,
            "exposure": f"${self._state.open_exposure_usd:.2f}",
            "daily_trades": self._state.daily_trades,
            "consecutive_losses": self._state.consecutive_losses,
        }
    
    def print_status(self) -> None:
        """Print formatted status."""
        status = self.get_status()
        
        print("=" * 50)
        print("RISK MANAGER STATUS")
        print("=" * 50)
        
        for key, value in status.items():
            print(f"  {key}: {value}")
        
        print("=" * 50)
