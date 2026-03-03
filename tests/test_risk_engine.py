"""Tests for Risk Engine."""

import pytest
from datetime import date
from decimal import Decimal

from src.engines.risk_engine import RiskEngine, SystemState, RiskState


class TestPositionSizing:
    """Test position sizing calculations."""
    
    def test_basic_position_size(self):
        """Test basic position sizing calculation."""
        engine = RiskEngine()
        
        size = engine.calculate_position_size(
            equity=Decimal("10000"),
            entry_price=Decimal("50000"),
            stop_loss_price=Decimal("49500"),
            risk_percent=Decimal("0.01"),  # 1% risk
        )
        
        # Risk amount = 10000 * 0.01 = 100
        # Stop distance = 50000 - 49500 = 500
        # Size = 100 / 500 = 0.2
        assert size == Decimal("0.2")
    
    def test_position_size_larger_stop(self):
        """Test position sizing with larger stop distance."""
        engine = RiskEngine()
        
        size = engine.calculate_position_size(
            equity=Decimal("10000"),
            entry_price=Decimal("50000"),
            stop_loss_price=Decimal("48000"),  # Larger stop
            risk_percent=Decimal("0.01"),
        )
        
        # Risk amount = 100
        # Stop distance = 2000
        # Size = 100 / 2000 = 0.05
        assert size == Decimal("0.05")
    
    def test_position_size_zero_stop_distance(self):
        """Test position sizing with zero stop distance returns 0."""
        engine = RiskEngine()
        
        size = engine.calculate_position_size(
            equity=Decimal("10000"),
            entry_price=Decimal("50000"),
            stop_loss_price=Decimal("50000"),  # Same as entry
            risk_percent=Decimal("0.01"),
        )
        
        assert size == Decimal("0")


class TestKillSwitch:
    """Test kill-switch conditions."""
    
    def test_daily_loss_halt(self):
        """Test system halts when daily loss exceeds limit."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        assert engine.can_trade is True
        
        # Simulate 3% loss (exceeds default 2% limit)
        engine.update_pnl(
            pnl=Decimal("-300"),
            equity=Decimal("9700"),
        )
        
        assert engine.is_halted is True
        assert engine.can_trade is False
        assert "loss limit" in engine.state.halt_reason.lower()
    
    def test_api_error_halt(self):
        """Test system halts after consecutive API errors."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        assert engine.can_trade is True
        
        # Simulate 5 consecutive API errors (default limit)
        for _ in range(5):
            engine.record_api_error()
        
        assert engine.is_halted is True
        assert "api error" in engine.state.halt_reason.lower()
    
    def test_api_error_cleared(self):
        """Test API errors cleared after successful call."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        # Add some errors
        engine.record_api_error()
        engine.record_api_error()
        
        assert engine.state.consecutive_api_errors == 2
        
        # Clear errors
        engine.clear_api_errors()
        
        assert engine.state.consecutive_api_errors == 0


class TestSystemState:
    """Test system state management."""
    
    def test_initial_state(self):
        """Test initial state is STOPPED."""
        engine = RiskEngine()
        
        assert engine.system_state == SystemState.STOPPED
        assert engine.can_trade is False
    
    def test_initialize_sets_running(self):
        """Test initialization sets state to RUNNING."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        assert engine.system_state == SystemState.RUNNING
        assert engine.can_trade is True
    
    def test_manual_halt(self):
        """Test manual halt."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        engine.manual_halt("Test halt")
        
        assert engine.is_halted is True
        assert engine.state.halt_reason == "Test halt"
    
    def test_resume_from_halt(self):
        """Test resuming from halt state."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        engine.manual_halt("Test halt")
        
        assert engine.is_halted is True
        
        success = engine.resume()
        
        assert success is True
        assert engine.is_halted is False
        assert engine.can_trade is True
    
    def test_stop(self):
        """Test stop sets state to STOPPED."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        engine.stop()
        
        assert engine.system_state == SystemState.STOPPED
        assert engine.can_trade is False


class TestRiskState:
    """Test risk state tracking."""
    
    def test_pnl_tracking(self):
        """Test daily PnL is tracked correctly."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        # First trade: +50
        engine.update_pnl(pnl=Decimal("50"), equity=Decimal("10050"))
        
        assert engine.state.daily_pnl == Decimal("50")
        assert engine.state.daily_trades == 1
        
        # Second trade: -20
        engine.update_pnl(pnl=Decimal("-20"), equity=Decimal("10030"))
        
        assert engine.state.daily_pnl == Decimal("30")
        assert engine.state.daily_trades == 2
    
    def test_pnl_percent_calculation(self):
        """Test daily PnL percent is calculated correctly."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        engine.update_pnl(pnl=Decimal("100"), equity=Decimal("10100"))
        
        assert engine.state.daily_pnl_percent == Decimal("0.01")  # 1%
    
    def test_status_summary(self):
        """Test status summary returns correct data."""
        engine = RiskEngine()
        engine.initialize(equity=Decimal("10000"))
        
        summary = engine.get_status_summary()
        
        assert summary["status"] == "RUNNING"
        assert summary["starting_equity"] == "10000"
        assert summary["is_halted"] is False
