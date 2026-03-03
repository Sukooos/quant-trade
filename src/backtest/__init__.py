"""Backtest package."""

from src.backtest.backtest_engine import BacktestEngine
from src.backtest.metrics import BacktestMetrics, calculate_metrics
from src.backtest.report import BacktestReport, generate_report
from src.backtest.monte_carlo import (
    MonteCarloResult,
    SimulationResult,
    simulate_from_returns,
    simulate_from_params,
    format_report as format_monte_carlo_report,
    save_monte_carlo_report,
    run_monte_carlo_from_backtest,
)
from src.backtest.edge_filters import (
    EdgeConfig,
    EdgeFilter,
    EdgeState,
    create_default_edge_filter,
    create_aggressive_edge_filter,
)

__all__ = [
    "BacktestEngine",
    "BacktestMetrics",
    "calculate_metrics",
    "BacktestReport",
    "generate_report",
    # Monte Carlo
    "MonteCarloResult",
    "SimulationResult",
    "simulate_from_returns",
    "simulate_from_params",
    "format_monte_carlo_report",
    "save_monte_carlo_report",
    "run_monte_carlo_from_backtest",
    # Edge Filters
    "EdgeConfig",
    "EdgeFilter",
    "EdgeState",
    "create_default_edge_filter",
    "create_aggressive_edge_filter",
]
