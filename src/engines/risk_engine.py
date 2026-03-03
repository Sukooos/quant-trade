"""
Risk Engine

Position sizing, daily loss tracking, and kill-switch logic.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from decimal import Decimal
from enum import Enum
from typing import Optional

from src.config import get_config
from src.utils.logger import get_logger, get_trade_logger


logger = get_logger(__name__)
trade_logger = get_trade_logger()


class SystemState(str, Enum):
    """System operational state."""
    RUNNING = "RUNNING"
    HALTED = "HALTED"
    STOPPED = "STOPPED"


@dataclass
class RiskState:
    """Current risk state for the day."""
    date: date
    starting_equity: Decimal
    current_equity: Decimal
    daily_pnl: Decimal = Decimal("0")
    daily_pnl_percent: Decimal = Decimal("0")
    daily_trades: int = 0
    consecutive_api_errors: int = 0
    last_data_update: Optional[datetime] = None
    is_halted: bool = False
    halt_reason: Optional[str] = None


class RiskEngine:
    """
    Risk management engine.
    
    Responsibilities:
    - Position sizing
    - Daily loss tracking
    - Kill-switch conditions
    - HALT state management
    """
    
    def __init__(self):
        self.config = get_config().risk
        self._state: Optional[RiskState] = None
        self._system_state: SystemState = SystemState.STOPPED
    
    @property
    def state(self) -> Optional[RiskState]:
        """Get current risk state."""
        return self._state
    
    @property
    def system_state(self) -> SystemState:
        """Get system operational state."""
        return self._system_state
    
    @property
    def is_halted(self) -> bool:
        """Check if system is halted."""
        return self._system_state == SystemState.HALTED
    
    @property
    def can_trade(self) -> bool:
        """Check if trading is allowed."""
        return (
            self._system_state == SystemState.RUNNING and
            self._state is not None and
            not self._state.is_halted
        )
    
    def initialize(self, equity: Decimal) -> None:
        """
        Initialize risk state for a new day.
        
        Args:
            equity: Starting equity for the day
        """
        today = date.today()
        
        self._state = RiskState(
            date=today,
            starting_equity=equity,
            current_equity=equity,
            last_data_update=datetime.now(timezone.utc),
        )
        
        self._system_state = SystemState.RUNNING
        logger.info(f"Risk engine initialized. Starting equity: {equity}")
    
    def calculate_position_size(
        self,
        equity: Decimal,
        entry_price: Decimal,
        stop_loss_price: Decimal,
        risk_percent: Optional[Decimal] = None,
    ) -> Decimal:
        """
        Calculate position size based on risk.
        
        Formula: size = (equity * risk_percent) / |entry - stop_loss|
        
        Args:
            equity: Current account equity
            entry_price: Planned entry price
            stop_loss_price: Stop loss price
            risk_percent: Optional override for risk percent
            
        Returns:
            Position size (in base currency units)
        """
        if risk_percent is None:
            risk_percent = get_config().trading.risk_per_trade
        
        stop_distance = abs(entry_price - stop_loss_price)
        
        if stop_distance == 0:
            logger.warning("Stop distance is 0, returning 0 size")
            return Decimal("0")
        
        risk_amount = equity * risk_percent
        size = risk_amount / stop_distance
        
        logger.debug(
            f"Position sizing: equity={equity}, risk={risk_percent}, "
            f"stop_distance={stop_distance}, size={size}"
        )
        
        return size
    
    def update_pnl(self, pnl: Decimal, equity: Decimal) -> None:
        """
        Update daily PnL after a trade.
        
        Args:
            pnl: Trade PnL
            equity: Current account equity
        """
        if self._state is None:
            return
        
        self._state.daily_pnl += pnl
        self._state.current_equity = equity
        self._state.daily_trades += 1
        
        if self._state.starting_equity > 0:
            self._state.daily_pnl_percent = (
                self._state.daily_pnl / self._state.starting_equity
            )
        
        logger.info(
            f"PnL updated: daily_pnl={self._state.daily_pnl}, "
            f"daily_pnl%={self._state.daily_pnl_percent:.4f}"
        )
        
        # Check kill-switch after PnL update
        self._check_kill_switch()
    
    def record_api_error(self) -> None:
        """Record an API error and check kill-switch."""
        if self._state is None:
            return
        
        self._state.consecutive_api_errors += 1
        logger.warning(
            f"API error recorded. Consecutive: {self._state.consecutive_api_errors}"
        )
        
        self._check_kill_switch()
    
    def clear_api_errors(self) -> None:
        """Clear API error counter after successful call."""
        if self._state is not None:
            self._state.consecutive_api_errors = 0
    
    def update_data_timestamp(self) -> None:
        """Update last data received timestamp."""
        if self._state is not None:
            self._state.last_data_update = datetime.now(timezone.utc)
    
    def check_data_staleness(self) -> bool:
        """
        Check if data is stale.
        
        Returns:
            True if data is stale
        """
        if self._state is None or self._state.last_data_update is None:
            return True
        
        now = datetime.now(timezone.utc)
        elapsed = (now - self._state.last_data_update).total_seconds() / 60
        
        is_stale = elapsed > self.config.data_stale_minutes
        
        if is_stale:
            logger.warning(f"Data is stale: {elapsed:.1f} minutes since last update")
        
        return is_stale
    
    def _check_kill_switch(self) -> None:
        """
        Check all kill-switch conditions.
        
        Conditions:
        1. Daily loss > max limit
        2. Consecutive API errors > max limit
        3. Data staleness > max limit
        """
        if self._state is None:
            return
        
        # Condition 1: Daily loss
        if self._state.daily_pnl_percent < -self.config.max_daily_loss_percent:
            self._halt(f"Daily loss limit exceeded: {self._state.daily_pnl_percent:.2%}")
            return
        
        # Condition 2: API errors
        if self._state.consecutive_api_errors >= self.config.max_api_errors:
            self._halt(
                f"API error streak: {self._state.consecutive_api_errors} consecutive errors"
            )
            return
        
        # Condition 3: Data staleness
        if self.check_data_staleness():
            self._halt(
                f"Data stale: >{self.config.data_stale_minutes} minutes without update"
            )
            return
    
    def _halt(self, reason: str) -> None:
        """
        Halt the system.
        
        When halted:
        - No new entries
        - No manual exits
        - Observation only
        """
        self._system_state = SystemState.HALTED
        
        if self._state is not None:
            self._state.is_halted = True
            self._state.halt_reason = reason
        
        trade_logger.log_halt(reason)
        logger.error(f"SYSTEM HALTED: {reason}")
    
    def manual_halt(self, reason: str = "Manual halt") -> None:
        """Manually halt the system."""
        self._halt(reason)
    
    def resume(self) -> bool:
        """
        Resume from halted state.
        
        Requires manual intervention.
        
        Returns:
            True if successfully resumed
        """
        if self._state is None:
            logger.error("Cannot resume: no state initialized")
            return False
        
        # Clear error counters
        self._state.consecutive_api_errors = 0
        self._state.is_halted = False
        self._state.halt_reason = None
        self._state.last_data_update = datetime.now(timezone.utc)
        
        self._system_state = SystemState.RUNNING
        logger.info("System resumed from halt state")
        
        return True
    
    def stop(self) -> None:
        """Stop the system gracefully."""
        self._system_state = SystemState.STOPPED
        logger.info("System stopped")
    
    def get_status_summary(self) -> dict:
        """Get a summary of current risk state."""
        if self._state is None:
            return {"status": "NOT_INITIALIZED"}
        
        return {
            "status": self._system_state.value,
            "date": str(self._state.date),
            "starting_equity": str(self._state.starting_equity),
            "current_equity": str(self._state.current_equity),
            "daily_pnl": str(self._state.daily_pnl),
            "daily_pnl_percent": f"{self._state.daily_pnl_percent:.2%}",
            "daily_trades": self._state.daily_trades,
            "is_halted": self._state.is_halted,
            "halt_reason": self._state.halt_reason,
            "api_errors": self._state.consecutive_api_errors,
        }
