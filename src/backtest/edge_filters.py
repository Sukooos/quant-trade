"""
Edge Filters

Implements validated edge improvements for the trading strategy.
Based on Monte Carlo analysis of historical trades.

Validated Improvements (Combined2):
- Weekday Filter: Only enter trades Monday-Friday
- Time Exit: Exit at break-even if position open > 72 hours

Impact (1% risk per trade):
- Expectancy: -0.0014R → +0.1017R
- P(DD > 25%): 15.4% → 1.3%
- Median Equity: 9,906 → 12,059
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from src.utils.logger import get_logger


logger = get_logger(__name__)


@dataclass
class EdgeConfig:
    """
    Configuration for edge filter rules.
    
    Each filter can be enabled/disabled independently.
    """
    # Weekday filter: Only enter on weekdays (Mon-Fri)
    weekday_filter_enabled: bool = True
    
    # Time-based exit: Close at break-even after max_hold_hours
    time_exit_enabled: bool = True
    max_hold_hours: float = 72.0
    
    # Break-even stop: Move SL to entry after profit_trigger_r
    # Requires candle-level monitoring in backtest engine
    breakeven_stop_enabled: bool = False
    breakeven_trigger_r: float = 0.5  # Move SL to BE after 0.5R profit
    
    # Loss streak cooldown: Skip entries after consecutive losses
    loss_streak_filter_enabled: bool = False
    max_consecutive_losses: int = 2
    cooldown_trades: int = 1  # Skip this many trades after streak


@dataclass
class EdgeState:
    """
    Runtime state for edge filter tracking.
    """
    consecutive_losses: int = 0
    trades_to_skip: int = 0
    
    def record_trade_result(self, is_win: bool) -> None:
        """Update state after a trade closes."""
        if is_win:
            self.consecutive_losses = 0
        else:
            self.consecutive_losses += 1
    
    def reset(self) -> None:
        """Reset state for new backtest."""
        self.consecutive_losses = 0
        self.trades_to_skip = 0


class EdgeFilter:
    """
    Applies edge filter rules to trading decisions.
    """
    
    def __init__(self, config: EdgeConfig = None):
        self.config = config or EdgeConfig()
        self.state = EdgeState()
    
    def reset(self) -> None:
        """Reset filter state."""
        self.state.reset()
    
    def should_enter(self, entry_time: datetime) -> tuple[bool, Optional[str]]:
        """
        Check if entry should be allowed.
        
        Args:
            entry_time: Proposed entry timestamp
            
        Returns:
            Tuple of (allowed, rejection_reason)
        """
        # Check weekday filter
        if self.config.weekday_filter_enabled:
            day_name = entry_time.strftime("%A")
            if day_name in ("Saturday", "Sunday"):
                return False, f"WEEKEND_FILTER: {day_name}"
        
        # Check loss streak cooldown
        if self.config.loss_streak_filter_enabled:
            if self.state.trades_to_skip > 0:
                self.state.trades_to_skip -= 1
                return False, f"LOSS_STREAK_COOLDOWN: {self.state.consecutive_losses} consecutive losses"
            
            if self.state.consecutive_losses >= self.config.max_consecutive_losses:
                self.state.trades_to_skip = self.config.cooldown_trades - 1
                return False, f"LOSS_STREAK_SKIP: {self.state.consecutive_losses} consecutive losses"
        
        return True, None
    
    def check_time_exit(
        self,
        entry_time: datetime,
        current_time: datetime,
        current_pnl_r: float,
    ) -> tuple[bool, Optional[str]]:
        """
        Check if position should be time-exited.
        
        Args:
            entry_time: Position entry timestamp
            current_time: Current candle timestamp
            current_pnl_r: Current unrealized PnL in R units
            
        Returns:
            Tuple of (should_exit, exit_reason)
        """
        if not self.config.time_exit_enabled:
            return False, None
        
        duration_hours = (current_time - entry_time).total_seconds() / 3600
        
        if duration_hours > self.config.max_hold_hours:
            # Only exit at break-even if trade is losing
            if current_pnl_r < 0:
                return True, f"TIME_EXIT_BE: {duration_hours:.1f}h > {self.config.max_hold_hours}h"
        
        return False, None
    
    def check_breakeven_stop(
        self,
        unrealized_pnl_r: float,
    ) -> tuple[bool, Optional[str]]:
        """
        Check if stop loss should be moved to break-even.
        
        Args:
            unrealized_pnl_r: Current unrealized PnL in R units
            
        Returns:
            Tuple of (should_move_sl, reason)
        """
        if not self.config.breakeven_stop_enabled:
            return False, None
        
        if unrealized_pnl_r >= self.config.breakeven_trigger_r:
            return True, f"BREAKEVEN_TRIGGER: {unrealized_pnl_r:.2f}R >= {self.config.breakeven_trigger_r}R"
        
        return False, None
    
    def record_trade(self, pnl_r: float) -> None:
        """
        Record a completed trade for state tracking.
        
        Args:
            pnl_r: Trade result in R units
        """
        is_win = pnl_r > 0
        self.state.record_trade_result(is_win)
        
        logger.debug(
            f"EdgeFilter: Trade {'WIN' if is_win else 'LOSS'} "
            f"| Consecutive losses: {self.state.consecutive_losses}"
        )


def create_default_edge_filter() -> EdgeFilter:
    """
    Create edge filter with validated optimal settings.
    
    Based on Monte Carlo analysis - Combined2 configuration:
    - Weekday filter: ON
    - Time exit at 72h: ON
    
    Returns:
        EdgeFilter with optimal configuration
    """
    config = EdgeConfig(
        weekday_filter_enabled=True,
        time_exit_enabled=True,
        max_hold_hours=72.0,
        breakeven_stop_enabled=False,
        loss_streak_filter_enabled=False,
    )
    return EdgeFilter(config)


def create_aggressive_edge_filter() -> EdgeFilter:
    """
    Create edge filter with all validated improvements enabled.
    
    Use with caution - may reduce trade frequency significantly.
    
    Returns:
        EdgeFilter with all filters enabled
    """
    config = EdgeConfig(
        weekday_filter_enabled=True,
        time_exit_enabled=True,
        max_hold_hours=72.0,
        breakeven_stop_enabled=True,
        breakeven_trigger_r=0.5,
        loss_streak_filter_enabled=True,
        max_consecutive_losses=2,
        cooldown_trades=1,
    )
    return EdgeFilter(config)
