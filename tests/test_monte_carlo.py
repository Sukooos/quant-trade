"""Tests for Monte Carlo Risk Simulation."""

import pytest
import numpy as np
from pathlib import Path
import tempfile
import json

from src.backtest.monte_carlo import (
    MonteCarloResult,
    SimulationResult,
    simulate_from_returns,
    simulate_from_params,
    format_report,
    save_monte_carlo_report,
    run_monte_carlo_from_backtest,
)


class TestSimulateFromReturns:
    """Test simulate_from_returns function."""
    
    def test_basic_simulation(self):
        """Test basic simulation runs and returns valid result."""
        returns_r = [1.5, -1.0, 2.0, -1.0, 1.0, -1.0, 1.5, 0.5]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            n_trades=50,
            initial_balance=1000.0,
            risk_per_trade=0.02,
            seed=42,
        )
        
        assert isinstance(result, MonteCarloResult)
        assert result.n_sims == 100
        assert result.n_trades == 50
        assert len(result.final_equities) == 100
        assert len(result.max_drawdowns) == 100
        assert len(result.ruin_flags) == 100
    
    def test_deterministic_with_seed(self):
        """Test that same seed produces same results."""
        returns_r = [2.0, -1.0, 1.5, -1.0, 1.0]
        
        result1 = simulate_from_returns(
            returns_r=returns_r,
            n_sims=50,
            n_trades=30,
            seed=12345,
        )
        
        result2 = simulate_from_returns(
            returns_r=returns_r,
            n_sims=50,
            n_trades=30,
            seed=12345,
        )
        
        assert result1.final_equities == result2.final_equities
        assert result1.max_drawdowns == result2.max_drawdowns
        assert result1.ruin_flags == result2.ruin_flags
    
    def test_drawdown_range(self):
        """Test that max_drawdown_pct is always in [0, 1]."""
        returns_r = [1.0, -1.0, 0.5, -1.0, 1.5]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=200,
            n_trades=100,
            seed=42,
        )
        
        for dd in result.max_drawdowns:
            assert 0 <= dd <= 1, f"Drawdown {dd} out of range [0, 1]"
    
    def test_ruin_trade_index_valid(self):
        """Test that ruin_trade_index is -1 or within valid range."""
        # Use losing returns to trigger some ruins
        returns_r = [-1.0, -1.0, 0.5, -1.0, 0.2]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            n_trades=50,
            initial_balance=1000.0,
            risk_per_trade=0.1,  # High risk to trigger ruins
            seed=42,
        )
        
        for i, idx in enumerate(result.ruin_trade_indices):
            if result.ruin_flags[i]:
                assert 0 <= idx < result.n_trades, f"Ruin index {idx} out of range"
            else:
                assert idx == -1, f"Expected -1 for non-ruined sim, got {idx}"
    
    def test_probability_of_ruin_range(self):
        """Test probability_of_ruin is in [0, 1]."""
        returns_r = [-1.0, 0.5, -1.0, 1.0]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
        )
        
        assert 0 <= result.probability_of_ruin <= 1
    
    def test_probability_drawdown_gt(self):
        """Test probability_drawdown_gt returns valid probability."""
        returns_r = [1.0, -1.0, 1.5, -1.0]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
        )
        
        # Test various thresholds
        for threshold in [0.1, 0.2, 0.3, 0.5, 0.8]:
            prob = result.probability_drawdown_gt(threshold)
            assert 0 <= prob <= 1, f"P(DD>{threshold}) = {prob} out of range"
    
    def test_empty_returns_raises(self):
        """Test that empty returns raises ValueError."""
        with pytest.raises(ValueError, match="cannot be empty"):
            simulate_from_returns(returns_r=[], n_sims=10)
    
    def test_default_n_trades(self):
        """Test that n_trades defaults to len(returns_r)."""
        returns_r = [1.0, -1.0, 0.5, -1.0, 1.5]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=10,
            seed=42,
        )
        
        assert result.n_trades == len(returns_r)
    
    def test_fixed_risk_amount(self):
        """Test simulation with fixed risk amount."""
        returns_r = [1.0, -1.0, 1.5, -1.0]
        
        result = simulate_from_returns(
            returns_r=returns_r,
            n_sims=50,
            n_trades=20,
            initial_balance=10000.0,
            fixed_risk_amount=100.0,
            seed=42,
        )
        
        assert isinstance(result, MonteCarloResult)
        assert len(result.final_equities) == 50


class TestSimulateFromParams:
    """Test simulate_from_params function."""
    
    def test_basic_parametric_simulation(self):
        """Test basic parametric simulation."""
        result = simulate_from_params(
            win_rate=0.5,
            reward_risk=2.0,
            n_trades=100,
            n_sims=100,
            seed=42,
        )
        
        assert isinstance(result, MonteCarloResult)
        assert result.n_sims == 100
        assert result.n_trades == 100
        assert len(result.final_equities) == 100
    
    def test_deterministic_with_seed(self):
        """Test that same seed produces same results."""
        result1 = simulate_from_params(
            win_rate=0.4,
            reward_risk=2.5,
            n_sims=50,
            seed=9999,
        )
        
        result2 = simulate_from_params(
            win_rate=0.4,
            reward_risk=2.5,
            n_sims=50,
            seed=9999,
        )
        
        assert result1.final_equities == result2.final_equities
        assert result1.max_drawdowns == result2.max_drawdowns
    
    def test_high_win_rate_low_ruin(self):
        """Test that high win rate with good RR has low ruin probability."""
        result = simulate_from_params(
            win_rate=0.6,
            reward_risk=2.0,
            n_trades=200,
            n_sims=500,
            risk_per_trade=0.01,  # Conservative
            seed=42,
        )
        
        # With 60% win rate and 2:1 RR, expectancy is very positive
        # Ruin should be very rare with 1% risk
        assert result.probability_of_ruin < 0.1
    
    def test_low_win_rate_high_ruin(self):
        """Test that low win rate with poor RR has higher ruin probability."""
        result = simulate_from_params(
            win_rate=0.3,
            reward_risk=1.0,
            n_trades=100,
            n_sims=200,
            risk_per_trade=0.1,  # Aggressive
            seed=42,
        )
        
        # With 30% win rate and 1:1 RR, negative expectancy
        # Combined with high risk, should see ruins
        assert result.probability_of_ruin > 0
    
    def test_invalid_win_rate_raises(self):
        """Test that invalid win rate raises ValueError."""
        with pytest.raises(ValueError, match="win_rate must be"):
            simulate_from_params(win_rate=1.5, reward_risk=2.0)
        
        with pytest.raises(ValueError, match="win_rate must be"):
            simulate_from_params(win_rate=-0.1, reward_risk=2.0)
    
    def test_invalid_reward_risk_raises(self):
        """Test that invalid reward_risk raises ValueError."""
        with pytest.raises(ValueError, match="reward_risk must be positive"):
            simulate_from_params(win_rate=0.5, reward_risk=0)
        
        with pytest.raises(ValueError, match="reward_risk must be positive"):
            simulate_from_params(win_rate=0.5, reward_risk=-1.0)


class TestMonteCarloResult:
    """Test MonteCarloResult dataclass methods."""
    
    def test_compute_summary(self):
        """Test that compute_summary populates all fields."""
        result = simulate_from_returns(
            returns_r=[1.0, -1.0, 1.5, -1.0, 0.5],
            n_sims=100,
            seed=42,
        )
        
        # Summary should be computed automatically
        assert result.mean_final_equity > 0
        assert result.median_final_equity > 0
        assert result.std_final_equity >= 0
        assert result.mean_max_drawdown >= 0
        assert result.median_max_drawdown >= 0
        
        # Percentiles should be populated
        assert len(result.equity_percentiles) > 0
        assert len(result.drawdown_percentiles) > 0
    
    def test_to_dict(self):
        """Test to_dict serialization."""
        result = simulate_from_returns(
            returns_r=[1.0, -1.0],
            n_sims=10,
            seed=42,
        )
        
        d = result.to_dict()
        
        assert "config" in d
        assert "summary" in d
        assert "equity_percentiles" in d
        assert "drawdown_percentiles" in d
        
        assert d["config"]["n_sims"] == 10
        assert "probability_of_ruin" in d["summary"]


class TestFormatReport:
    """Test report formatting."""
    
    def test_format_report_structure(self):
        """Test that report has expected sections."""
        result = simulate_from_returns(
            returns_r=[1.0, -1.0, 1.5, -1.0],
            n_sims=50,
            seed=42,
        )
        
        report = format_report(result)
        
        assert "MONTE CARLO RISK SIMULATION REPORT" in report
        assert "CONFIGURATION" in report
        assert "RISK METRICS" in report
        assert "EQUITY DISTRIBUTION" in report
        assert "DRAWDOWN DISTRIBUTION" in report
        assert "VERDICT" in report
    
    def test_format_report_contains_key_metrics(self):
        """Test that report contains key metrics."""
        result = simulate_from_returns(
            returns_r=[1.0, -1.0, 1.5],
            n_sims=50,
            seed=42,
        )
        
        report = format_report(result)
        
        assert "Probability of Ruin" in report
        assert "Mean Final Equity" in report
        assert "Median Max Drawdown" in report
        assert "P(Drawdown > 20%)" in report


class TestSaveReport:
    """Test report saving."""
    
    def test_save_monte_carlo_report(self):
        """Test that save creates expected files."""
        result = simulate_from_returns(
            returns_r=[1.0, -1.0, 1.5],
            n_sims=20,
            seed=42,
        )
        
        with tempfile.TemporaryDirectory() as tmpdir:
            summary_path = save_monte_carlo_report(result, tmpdir, "test_mc")
            
            # Check files were created
            files = list(Path(tmpdir).glob("test_mc_*"))
            assert len(files) == 2  # summary.txt and results.json
            
            # Check summary file exists and has content
            assert Path(summary_path).exists()
            with open(summary_path, "r") as f:
                content = f.read()
                assert "MONTE CARLO" in content


class TestRunFromBacktest:
    """Test integration with backtest output files."""
    
    def test_run_from_backtest_trades(self):
        """Test loading trades from JSON file."""
        # Create mock trades file
        trades = [
            {"pnl_r": "1.33", "side": "BUY"},
            {"pnl_r": "-1.00", "side": "BUY"},
            {"pnl_r": "1.50", "side": "SELL"},
            {"pnl_r": "-1.00", "side": "SELL"},
            {"pnl_r": "2.00", "side": "BUY"},
        ]
        
        with tempfile.TemporaryDirectory() as tmpdir:
            trades_path = Path(tmpdir) / "trades.json"
            with open(trades_path, "w") as f:
                json.dump(trades, f)
            
            result = run_monte_carlo_from_backtest(
                trades_json_path=str(trades_path),
                n_sims=50,
                initial_balance=10000.0,
                output_dir=tmpdir,
                save_report=False,
            )
            
            assert isinstance(result, MonteCarloResult)
            assert result.n_trades == len(trades)
    
    def test_empty_trades_file_raises(self):
        """Test that empty trades file raises ValueError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            trades_path = Path(tmpdir) / "empty_trades.json"
            with open(trades_path, "w") as f:
                json.dump([], f)
            
            with pytest.raises(ValueError, match="No valid trades"):
                run_monte_carlo_from_backtest(
                    trades_json_path=str(trades_path),
                    n_sims=10,
                )


class TestEdgeCases:
    """Test edge cases and boundary conditions."""
    
    def test_single_trade(self):
        """Test simulation with single trade in returns."""
        result = simulate_from_returns(
            returns_r=[1.0],
            n_sims=50,
            n_trades=10,
            seed=42,
        )
        
        assert isinstance(result, MonteCarloResult)
        assert len(result.final_equities) == 50
    
    def test_all_winning_trades(self):
        """Test with all winning trades."""
        result = simulate_from_returns(
            returns_r=[1.0, 1.5, 2.0, 1.0],
            n_sims=50,
            n_trades=20,
            seed=42,
        )
        
        # Should have no ruins
        assert result.probability_of_ruin == 0.0
        
        # All final equities should be above initial
        for eq in result.final_equities:
            assert eq > result.initial_balance
    
    def test_all_losing_trades(self):
        """Test with all losing trades."""
        result = simulate_from_returns(
            returns_r=[-1.0, -1.0, -1.0],
            n_sims=50,
            n_trades=20,
            risk_per_trade=0.05,
            seed=42,
        )
        
        # All should have losses
        for eq in result.final_equities:
            assert eq < result.initial_balance
    
    def test_fees_reduce_equity(self):
        """Test that fees reduce final equity."""
        returns_r = [1.0, -1.0, 1.0, -1.0]
        
        result_no_fee = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
            fee_rate=0.0,
        )
        
        result_with_fee = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
            fee_rate=0.01,
        )
        
        # Fees should reduce mean equity
        assert result_with_fee.mean_final_equity < result_no_fee.mean_final_equity
    
    def test_slippage_reduces_equity(self):
        """Test that slippage reduces final equity."""
        returns_r = [1.0, -1.0, 1.0, -1.0]
        
        result_no_slip = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
            slippage_r=0.0,
        )
        
        result_with_slip = simulate_from_returns(
            returns_r=returns_r,
            n_sims=100,
            seed=42,
            slippage_r=0.1,
        )
        
        # Slippage should reduce mean equity
        assert result_with_slip.mean_final_equity < result_no_slip.mean_final_equity
