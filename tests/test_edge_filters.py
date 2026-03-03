"""
Tests for Edge Filters

Validates the edge filter implementation for weekday filter,
time-based exit, and loss streak management.
"""

import pytest
from datetime import datetime, timezone, timedelta

from src.backtest.edge_filters import (
    EdgeConfig,
    EdgeFilter,
    EdgeState,
    create_default_edge_filter,
    create_aggressive_edge_filter,
)


class TestEdgeConfig:
    """Test EdgeConfig dataclass."""
    
    def test_default_config(self):
        """Default config has weekday and time exit enabled."""
        config = EdgeConfig()
        assert config.weekday_filter_enabled is True
        assert config.time_exit_enabled is True
        assert config.max_hold_hours == 72.0
        assert config.breakeven_stop_enabled is False
        assert config.loss_streak_filter_enabled is False
    
    def test_custom_config(self):
        """Can customize config values."""
        config = EdgeConfig(
            weekday_filter_enabled=False,
            max_hold_hours=48.0,
            breakeven_stop_enabled=True,
            breakeven_trigger_r=0.3,
        )
        assert config.weekday_filter_enabled is False
        assert config.max_hold_hours == 48.0
        assert config.breakeven_stop_enabled is True
        assert config.breakeven_trigger_r == 0.3


class TestEdgeState:
    """Test EdgeState runtime tracking."""
    
    def test_initial_state(self):
        """Initial state has zero losses."""
        state = EdgeState()
        assert state.consecutive_losses == 0
        assert state.trades_to_skip == 0
    
    def test_record_win(self):
        """Win resets consecutive losses."""
        state = EdgeState()
        state.consecutive_losses = 3
        state.record_trade_result(is_win=True)
        assert state.consecutive_losses == 0
    
    def test_record_loss(self):
        """Loss increments consecutive losses."""
        state = EdgeState()
        state.record_trade_result(is_win=False)
        assert state.consecutive_losses == 1
        state.record_trade_result(is_win=False)
        assert state.consecutive_losses == 2
    
    def test_reset(self):
        """Reset clears all state."""
        state = EdgeState()
        state.consecutive_losses = 5
        state.trades_to_skip = 2
        state.reset()
        assert state.consecutive_losses == 0
        assert state.trades_to_skip == 0


class TestWeekdayFilter:
    """Test weekday filter logic."""
    
    def test_allows_weekday_entry(self):
        """Allows entries on weekdays."""
        config = EdgeConfig(weekday_filter_enabled=True)
        filter = EdgeFilter(config)
        
        # Monday
        monday = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(monday)
        assert allowed is True
        assert reason is None
        
        # Friday
        friday = datetime(2024, 1, 5, 15, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(friday)
        assert allowed is True
        assert reason is None
    
    def test_blocks_weekend_entry(self):
        """Blocks entries on weekends."""
        config = EdgeConfig(weekday_filter_enabled=True)
        filter = EdgeFilter(config)
        
        # Saturday
        saturday = datetime(2024, 1, 6, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(saturday)
        assert allowed is False
        assert "WEEKEND_FILTER" in reason
        assert "Saturday" in reason
        
        # Sunday
        sunday = datetime(2024, 1, 7, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(sunday)
        assert allowed is False
        assert "WEEKEND_FILTER" in reason
        assert "Sunday" in reason
    
    def test_weekday_filter_disabled(self):
        """When disabled, allows weekend entries."""
        config = EdgeConfig(weekday_filter_enabled=False)
        filter = EdgeFilter(config)
        
        saturday = datetime(2024, 1, 6, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(saturday)
        assert allowed is True
        assert reason is None


class TestTimeExit:
    """Test time-based exit logic."""
    
    def test_no_exit_within_time_limit(self):
        """No exit if position held less than max_hold_hours."""
        config = EdgeConfig(time_exit_enabled=True, max_hold_hours=72.0)
        filter = EdgeFilter(config)
        
        entry = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        current = entry + timedelta(hours=48)
        
        should_exit, reason = filter.check_time_exit(entry, current, -0.5)
        assert should_exit is False
        assert reason is None
    
    def test_exit_after_time_limit_losing(self):
        """Exit at BE if position held longer than max_hold_hours and losing."""
        config = EdgeConfig(time_exit_enabled=True, max_hold_hours=72.0)
        filter = EdgeFilter(config)
        
        entry = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        current = entry + timedelta(hours=73)
        
        should_exit, reason = filter.check_time_exit(entry, current, -0.5)
        assert should_exit is True
        assert "TIME_EXIT_BE" in reason
        assert "73" in reason
    
    def test_no_exit_after_time_limit_winning(self):
        """No exit if position is winning (let winners run)."""
        config = EdgeConfig(time_exit_enabled=True, max_hold_hours=72.0)
        filter = EdgeFilter(config)
        
        entry = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        current = entry + timedelta(hours=73)
        
        # Position is profitable
        should_exit, reason = filter.check_time_exit(entry, current, 0.5)
        assert should_exit is False
        assert reason is None
    
    def test_time_exit_disabled(self):
        """When disabled, no time exit."""
        config = EdgeConfig(time_exit_enabled=False)
        filter = EdgeFilter(config)
        
        entry = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        current = entry + timedelta(hours=100)
        
        should_exit, reason = filter.check_time_exit(entry, current, -0.5)
        assert should_exit is False
        assert reason is None


class TestBreakevenStop:
    """Test break-even stop logic."""
    
    def test_no_move_before_trigger(self):
        """Don't move SL before trigger hit."""
        config = EdgeConfig(breakeven_stop_enabled=True, breakeven_trigger_r=0.5)
        filter = EdgeFilter(config)
        
        should_move, reason = filter.check_breakeven_stop(0.3)
        assert should_move is False
        assert reason is None
    
    def test_move_at_trigger(self):
        """Move SL when trigger hit."""
        config = EdgeConfig(breakeven_stop_enabled=True, breakeven_trigger_r=0.5)
        filter = EdgeFilter(config)
        
        should_move, reason = filter.check_breakeven_stop(0.5)
        assert should_move is True
        assert "BREAKEVEN_TRIGGER" in reason
    
    def test_move_above_trigger(self):
        """Move SL when above trigger."""
        config = EdgeConfig(breakeven_stop_enabled=True, breakeven_trigger_r=0.5)
        filter = EdgeFilter(config)
        
        should_move, reason = filter.check_breakeven_stop(0.8)
        assert should_move is True
        assert "BREAKEVEN_TRIGGER" in reason
    
    def test_breakeven_disabled(self):
        """When disabled, never move."""
        config = EdgeConfig(breakeven_stop_enabled=False)
        filter = EdgeFilter(config)
        
        should_move, reason = filter.check_breakeven_stop(1.0)
        assert should_move is False
        assert reason is None


class TestLossStreakFilter:
    """Test loss streak cooldown logic."""
    
    def test_allows_entry_before_streak(self):
        """Allows entries before streak threshold."""
        config = EdgeConfig(
            loss_streak_filter_enabled=True,
            max_consecutive_losses=2,
            cooldown_trades=1,
            weekday_filter_enabled=False,
        )
        filter = EdgeFilter(config)
        
        filter.state.consecutive_losses = 1
        
        entry_time = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(entry_time)
        assert allowed is True
    
    def test_blocks_after_streak(self):
        """Blocks entries after consecutive losses hit threshold."""
        config = EdgeConfig(
            loss_streak_filter_enabled=True,
            max_consecutive_losses=2,
            cooldown_trades=1,
            weekday_filter_enabled=False,
        )
        filter = EdgeFilter(config)
        
        filter.state.consecutive_losses = 2
        
        entry_time = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(entry_time)
        assert allowed is False
        assert "LOSS_STREAK" in reason
    
    def test_loss_streak_disabled(self):
        """When disabled, allows entry after losses."""
        config = EdgeConfig(
            loss_streak_filter_enabled=False,
            weekday_filter_enabled=False,
        )
        filter = EdgeFilter(config)
        
        filter.state.consecutive_losses = 10
        
        entry_time = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(entry_time)
        assert allowed is True


class TestEdgeFilterIntegration:
    """Integration tests for EdgeFilter."""
    
    def test_record_trade(self):
        """record_trade updates state correctly."""
        filter = EdgeFilter()
        
        # Win
        filter.record_trade(1.33)
        assert filter.state.consecutive_losses == 0
        
        # Loss
        filter.record_trade(-1.0)
        assert filter.state.consecutive_losses == 1
        
        # Loss
        filter.record_trade(-1.0)
        assert filter.state.consecutive_losses == 2
        
        # Win resets
        filter.record_trade(1.5)
        assert filter.state.consecutive_losses == 0
    
    def test_reset(self):
        """reset() clears all state."""
        filter = EdgeFilter()
        filter.state.consecutive_losses = 5
        filter.state.trades_to_skip = 2
        
        filter.reset()
        
        assert filter.state.consecutive_losses == 0
        assert filter.state.trades_to_skip == 0
    
    def test_default_edge_filter(self):
        """create_default_edge_filter returns correct config."""
        filter = create_default_edge_filter()
        
        assert filter.config.weekday_filter_enabled is True
        assert filter.config.time_exit_enabled is True
        assert filter.config.max_hold_hours == 72.0
        assert filter.config.breakeven_stop_enabled is False
        assert filter.config.loss_streak_filter_enabled is False
    
    def test_aggressive_edge_filter(self):
        """create_aggressive_edge_filter returns all filters enabled."""
        filter = create_aggressive_edge_filter()
        
        assert filter.config.weekday_filter_enabled is True
        assert filter.config.time_exit_enabled is True
        assert filter.config.breakeven_stop_enabled is True
        assert filter.config.loss_streak_filter_enabled is True


class TestCombinedFilters:
    """Test multiple filters working together."""
    
    def test_weekday_and_time_exit_combined(self):
        """Weekday filter + time exit work together."""
        config = EdgeConfig(
            weekday_filter_enabled=True,
            time_exit_enabled=True,
            max_hold_hours=48.0,
        )
        filter = EdgeFilter(config)
        
        # Saturday entry blocked
        saturday = datetime(2024, 1, 6, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(saturday)
        assert allowed is False
        
        # Monday entry allowed
        monday = datetime(2024, 1, 8, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(monday)
        assert allowed is True
        
        # Time exit after 50h with loss
        current = monday + timedelta(hours=50)
        should_exit, reason = filter.check_time_exit(monday, current, -0.3)
        assert should_exit is True
    
    def test_all_filters_combined(self):
        """All filters work together without interference."""
        config = EdgeConfig(
            weekday_filter_enabled=True,
            time_exit_enabled=True,
            max_hold_hours=72.0,
            breakeven_stop_enabled=True,
            breakeven_trigger_r=0.5,
            loss_streak_filter_enabled=True,
            max_consecutive_losses=2,
        )
        filter = EdgeFilter(config)
        
        # Monday entry allowed with no losses
        monday = datetime(2024, 1, 8, 10, 0, 0, tzinfo=timezone.utc)
        allowed, reason = filter.should_enter(monday)
        assert allowed is True
        
        # Record 2 losses
        filter.record_trade(-1.0)
        filter.record_trade(-1.0)
        
        # Next entry blocked by loss streak
        allowed, reason = filter.should_enter(monday + timedelta(days=1))
        assert allowed is False
        assert "LOSS_STREAK" in reason
