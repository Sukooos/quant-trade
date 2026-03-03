"""
Monte Carlo Risk Simulation

Simulate portfolio outcomes using resampling or parametric generation.
Provides probability of ruin, drawdown distributions, and risk metrics.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Dict, Any
import json
from pathlib import Path
from datetime import datetime

import numpy as np

from src.utils.logger import get_logger


logger = get_logger(__name__)


# Default percentiles for distribution analysis
DEFAULT_PERCENTILES = [1, 5, 10, 25, 50, 75, 90, 95, 99]


@dataclass
class SimulationResult:
    """Result of a single Monte Carlo simulation run."""
    final_equity: float
    max_drawdown_pct: float  # 0..1
    ruin_flag: bool
    ruin_trade_index: int  # -1 if not ruined
    longest_losing_streak: int
    time_to_recovery: int  # trades to recover from max DD peak, -1 if never


@dataclass
class MonteCarloResult:
    """
    Complete Monte Carlo simulation results.
    
    Contains all simulation runs and summary statistics.
    """
    # Configuration
    n_sims: int
    n_trades: int
    initial_balance: float
    risk_per_trade: float
    ruin_threshold: float
    fee_rate: float
    slippage_r: float
    
    # Raw results
    final_equities: List[float] = field(default_factory=list)
    max_drawdowns: List[float] = field(default_factory=list)  # as 0..1
    ruin_flags: List[bool] = field(default_factory=list)
    ruin_trade_indices: List[int] = field(default_factory=list)
    losing_streaks: List[int] = field(default_factory=list)
    recovery_times: List[int] = field(default_factory=list)
    
    # Summary statistics (computed after simulation)
    mean_final_equity: float = 0.0
    median_final_equity: float = 0.0
    std_final_equity: float = 0.0
    mean_max_drawdown: float = 0.0
    median_max_drawdown: float = 0.0
    
    # Percentiles for final equity and drawdown
    equity_percentiles: Dict[int, float] = field(default_factory=dict)
    drawdown_percentiles: Dict[int, float] = field(default_factory=dict)
    
    def compute_summary(self) -> None:
        """Compute summary statistics from raw results."""
        if not self.final_equities:
            return
        
        arr_equity = np.array(self.final_equities)
        arr_dd = np.array(self.max_drawdowns)
        
        self.mean_final_equity = float(np.mean(arr_equity))
        self.median_final_equity = float(np.median(arr_equity))
        self.std_final_equity = float(np.std(arr_equity))
        self.mean_max_drawdown = float(np.mean(arr_dd))
        self.median_max_drawdown = float(np.median(arr_dd))
        
        # Compute percentiles
        for p in DEFAULT_PERCENTILES:
            self.equity_percentiles[p] = float(np.percentile(arr_equity, p))
            self.drawdown_percentiles[p] = float(np.percentile(arr_dd, p))
    
    @property
    def probability_of_ruin(self) -> float:
        """Probability of hitting ruin threshold (0..1)."""
        if not self.ruin_flags:
            return 0.0
        return sum(self.ruin_flags) / len(self.ruin_flags)
    
    def probability_drawdown_gt(self, threshold: float) -> float:
        """
        Probability of max drawdown exceeding threshold.
        
        Args:
            threshold: Drawdown threshold as decimal (e.g., 0.2 for 20%)
            
        Returns:
            Probability (0..1)
        """
        if not self.max_drawdowns:
            return 0.0
        return sum(1 for dd in self.max_drawdowns if dd > threshold) / len(self.max_drawdowns)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "config": {
                "n_sims": self.n_sims,
                "n_trades": self.n_trades,
                "initial_balance": self.initial_balance,
                "risk_per_trade": self.risk_per_trade,
                "ruin_threshold": self.ruin_threshold,
                "fee_rate": self.fee_rate,
                "slippage_r": self.slippage_r,
            },
            "summary": {
                "probability_of_ruin": f"{self.probability_of_ruin:.4f}",
                "mean_final_equity": f"{self.mean_final_equity:.2f}",
                "median_final_equity": f"{self.median_final_equity:.2f}",
                "std_final_equity": f"{self.std_final_equity:.2f}",
                "mean_max_drawdown": f"{self.mean_max_drawdown:.2%}",
                "median_max_drawdown": f"{self.median_max_drawdown:.2%}",
            },
            "equity_percentiles": {
                f"p{k}": f"{v:.2f}" for k, v in self.equity_percentiles.items()
            },
            "drawdown_percentiles": {
                f"p{k}": f"{v:.2%}" for k, v in self.drawdown_percentiles.items()
            },
        }


def _run_single_sim(
    returns_r: np.ndarray,
    n_trades: int,
    initial_balance: float,
    risk_per_trade: float,
    ruin_threshold: float,
    fee_rate: float,
    slippage_r: float,
    fixed_risk_amount: Optional[float],
    rng: np.random.Generator,
) -> SimulationResult:
    """
    Run a single Monte Carlo simulation.
    
    Args:
        returns_r: Array of R-multiples to sample from
        n_trades: Number of trades to simulate
        initial_balance: Starting equity
        risk_per_trade: Fraction of equity risked per trade
        ruin_threshold: Equity level considered ruin
        fee_rate: Fee as fraction of trade value
        slippage_r: Slippage as R-multiple deduction
        fixed_risk_amount: If set, use fixed $ risk instead of % risk
        rng: NumPy random generator
        
    Returns:
        SimulationResult for this simulation
    """
    equity = initial_balance
    peak = initial_balance
    max_dd_pct = 0.0
    
    ruin_flag = False
    ruin_trade_idx = -1
    
    losing_streak = 0
    longest_losing_streak = 0
    
    # For time to recovery
    in_drawdown = False
    dd_peak_equity = initial_balance
    trades_since_peak = 0
    time_to_recovery = -1
    max_dd_trade_idx = 0
    
    # Resample trades with replacement
    sampled_indices = rng.integers(0, len(returns_r), size=n_trades)
    
    for i, idx in enumerate(sampled_indices):
        if ruin_flag:
            break
        
        # Get R-multiple for this trade
        r_multiple = returns_r[idx] - slippage_r
        
        # Calculate risk amount
        if fixed_risk_amount is not None:
            risk_amount = fixed_risk_amount
        else:
            risk_amount = equity * risk_per_trade
        
        # Calculate PnL
        pnl = r_multiple * risk_amount
        
        # Deduct fees (approximate: fee on notional ~ risk_amount / typical_stop_pct)
        # Simplified: fee on risk amount * leverage factor
        if fee_rate > 0:
            # Approximate notional as risk_amount / stop_fraction
            # For simplicity, deduct fee proportional to risk
            fee = risk_amount * fee_rate * 2  # Entry + exit
            pnl -= fee
        
        # Update equity
        equity += pnl
        
        # Track streaks
        if pnl < 0:
            losing_streak += 1
            longest_losing_streak = max(longest_losing_streak, losing_streak)
        else:
            losing_streak = 0
        
        # Track drawdown
        if equity > peak:
            peak = equity
            if in_drawdown and time_to_recovery == -1:
                time_to_recovery = i - max_dd_trade_idx
            in_drawdown = False
        else:
            dd = (peak - equity) / peak if peak > 0 else 0
            if dd > max_dd_pct:
                max_dd_pct = dd
                max_dd_trade_idx = i
                in_drawdown = True
        
        # Check ruin
        if equity <= ruin_threshold:
            ruin_flag = True
            ruin_trade_idx = i
    
    return SimulationResult(
        final_equity=equity,
        max_drawdown_pct=max_dd_pct,
        ruin_flag=ruin_flag,
        ruin_trade_index=ruin_trade_idx,
        longest_losing_streak=longest_losing_streak,
        time_to_recovery=time_to_recovery,
    )


def simulate_from_returns(
    returns_r: Sequence[float],
    n_sims: int = 10_000,
    n_trades: Optional[int] = None,
    initial_balance: float = 1000.0,
    risk_per_trade: float = 0.01,
    ruin_threshold: Optional[float] = None,
    fixed_risk_amount: Optional[float] = None,
    fee_rate: float = 0.0,
    slippage_r: float = 0.0,
    seed: Optional[int] = None,
) -> MonteCarloResult:
    """
    Run Monte Carlo simulation using historical trade R-multiples.
    
    Resamples from provided returns with replacement to simulate
    possible equity paths.
    
    Args:
        returns_r: Per-trade results as R-multiples (+2.0, -1.0, etc.)
        n_sims: Number of simulations to run (default: 10,000)
        n_trades: Trades per simulation (default: len(returns_r))
        initial_balance: Starting equity (default: 1000.0)
        risk_per_trade: Fraction of equity risked per trade (default: 0.01)
        ruin_threshold: Equity level considered ruin (default: 0.2 * initial)
        fixed_risk_amount: If provided, use fixed $ risk instead of % risk
        fee_rate: Fee as fraction (default: 0.0)
        slippage_r: Slippage as R-multiple deduction (default: 0.0)
        seed: Random seed for reproducibility
        
    Returns:
        MonteCarloResult with all simulation data and statistics
    """
    if not returns_r:
        raise ValueError("returns_r cannot be empty")
    
    returns_arr = np.array(returns_r, dtype=np.float64)
    
    if n_trades is None:
        n_trades = len(returns_arr)
    
    if ruin_threshold is None:
        ruin_threshold = 0.2 * initial_balance
    
    rng = np.random.default_rng(seed)
    
    logger.info(
        f"Starting Monte Carlo simulation: n_sims={n_sims}, n_trades={n_trades}, "
        f"initial_balance={initial_balance}, risk_per_trade={risk_per_trade:.2%}"
    )
    
    result = MonteCarloResult(
        n_sims=n_sims,
        n_trades=n_trades,
        initial_balance=initial_balance,
        risk_per_trade=risk_per_trade,
        ruin_threshold=ruin_threshold,
        fee_rate=fee_rate,
        slippage_r=slippage_r,
    )
    
    for _ in range(n_sims):
        sim_result = _run_single_sim(
            returns_r=returns_arr,
            n_trades=n_trades,
            initial_balance=initial_balance,
            risk_per_trade=risk_per_trade,
            ruin_threshold=ruin_threshold,
            fee_rate=fee_rate,
            slippage_r=slippage_r,
            fixed_risk_amount=fixed_risk_amount,
            rng=rng,
        )
        
        result.final_equities.append(sim_result.final_equity)
        result.max_drawdowns.append(sim_result.max_drawdown_pct)
        result.ruin_flags.append(sim_result.ruin_flag)
        result.ruin_trade_indices.append(sim_result.ruin_trade_index)
        result.losing_streaks.append(sim_result.longest_losing_streak)
        result.recovery_times.append(sim_result.time_to_recovery)
    
    result.compute_summary()
    
    logger.info(
        f"Monte Carlo complete: P(ruin)={result.probability_of_ruin:.2%}, "
        f"median_equity={result.median_final_equity:.2f}, "
        f"median_dd={result.median_max_drawdown:.2%}"
    )
    
    return result


def simulate_from_params(
    win_rate: float,
    reward_risk: float,
    loss_r: float = -1.0,
    n_trades: int = 100,
    n_sims: int = 10_000,
    initial_balance: float = 1000.0,
    risk_per_trade: float = 0.01,
    ruin_threshold: Optional[float] = None,
    fixed_risk_amount: Optional[float] = None,
    fee_rate: float = 0.0,
    slippage_r: float = 0.0,
    seed: Optional[int] = None,
) -> MonteCarloResult:
    """
    Run Monte Carlo simulation using parametric generation.
    
    Generates synthetic trade outcomes using Bernoulli trials with
    specified win rate and reward:risk ratio.
    
    Args:
        win_rate: Probability of winning trade (0..1)
        reward_risk: Reward-to-risk ratio (e.g., 2.0 for 2:1)
        loss_r: R-multiple for losing trades (default: -1.0)
        n_trades: Trades per simulation (default: 100)
        n_sims: Number of simulations to run (default: 10,000)
        initial_balance: Starting equity (default: 1000.0)
        risk_per_trade: Fraction of equity risked per trade (default: 0.01)
        ruin_threshold: Equity level considered ruin (default: 0.2 * initial)
        fixed_risk_amount: If provided, use fixed $ risk instead of % risk
        fee_rate: Fee as fraction (default: 0.0)
        slippage_r: Slippage as R-multiple deduction (default: 0.0)
        seed: Random seed for reproducibility
        
    Returns:
        MonteCarloResult with all simulation data and statistics
    """
    if not 0 <= win_rate <= 1:
        raise ValueError(f"win_rate must be between 0 and 1, got {win_rate}")
    
    if reward_risk <= 0:
        raise ValueError(f"reward_risk must be positive, got {reward_risk}")
    
    if ruin_threshold is None:
        ruin_threshold = 0.2 * initial_balance
    
    rng = np.random.default_rng(seed)
    
    # Calculate win R-multiple from reward:risk ratio
    win_r = reward_risk * abs(loss_r)
    
    logger.info(
        f"Starting Monte Carlo simulation (parametric): "
        f"win_rate={win_rate:.1%}, RR={reward_risk:.1f}:1, "
        f"n_sims={n_sims}, n_trades={n_trades}"
    )
    
    result = MonteCarloResult(
        n_sims=n_sims,
        n_trades=n_trades,
        initial_balance=initial_balance,
        risk_per_trade=risk_per_trade,
        ruin_threshold=ruin_threshold,
        fee_rate=fee_rate,
        slippage_r=slippage_r,
    )
    
    for _ in range(n_sims):
        # Generate Bernoulli outcomes for this simulation
        outcomes = rng.random(n_trades) < win_rate
        returns = np.where(outcomes, win_r, loss_r)
        
        sim_result = _run_single_sim(
            returns_r=returns,
            n_trades=n_trades,
            initial_balance=initial_balance,
            risk_per_trade=risk_per_trade,
            ruin_threshold=ruin_threshold,
            fee_rate=fee_rate,
            slippage_r=slippage_r,
            fixed_risk_amount=fixed_risk_amount,
            rng=rng,
        )
        
        result.final_equities.append(sim_result.final_equity)
        result.max_drawdowns.append(sim_result.max_drawdown_pct)
        result.ruin_flags.append(sim_result.ruin_flag)
        result.ruin_trade_indices.append(sim_result.ruin_trade_index)
        result.losing_streaks.append(sim_result.longest_losing_streak)
        result.recovery_times.append(sim_result.time_to_recovery)
    
    result.compute_summary()
    
    logger.info(
        f"Monte Carlo complete: P(ruin)={result.probability_of_ruin:.2%}, "
        f"median_equity={result.median_final_equity:.2f}, "
        f"median_dd={result.median_max_drawdown:.2%}"
    )
    
    return result


def format_report(result: MonteCarloResult) -> str:
    """
    Format Monte Carlo results as ASCII report.
    
    Matches the style of existing backtest reports.
    
    Args:
        result: MonteCarloResult to format
        
    Returns:
        Formatted string report
    """
    lines = [
        "=" * 60,
        "MONTE CARLO RISK SIMULATION REPORT",
        f"Generated: {datetime.now().isoformat()}",
        "=" * 60,
        "",
        "--- CONFIGURATION ---",
        f"Simulations:       {result.n_sims:,}",
        f"Trades/Sim:        {result.n_trades:,}",
        f"Initial Balance:   {result.initial_balance:,.2f}",
        f"Risk per Trade:    {result.risk_per_trade:.2%}",
        f"Ruin Threshold:    {result.ruin_threshold:,.2f}",
        f"Fee Rate:          {result.fee_rate:.4f}",
        f"Slippage (R):      {result.slippage_r:.4f}",
        "",
        "--- RISK METRICS ---",
        f"Probability of Ruin:     {result.probability_of_ruin:.2%}",
        f"P(Drawdown > 20%):       {result.probability_drawdown_gt(0.20):.2%}",
        f"P(Drawdown > 30%):       {result.probability_drawdown_gt(0.30):.2%}",
        f"P(Drawdown > 50%):       {result.probability_drawdown_gt(0.50):.2%}",
        "",
        "--- EQUITY DISTRIBUTION ---",
        f"Mean Final Equity:       {result.mean_final_equity:,.2f}",
        f"Median Final Equity:     {result.median_final_equity:,.2f}",
        f"Std Dev:                 {result.std_final_equity:,.2f}",
        "",
        "Equity Percentiles:",
    ]
    
    for p in DEFAULT_PERCENTILES:
        if p in result.equity_percentiles:
            lines.append(f"  {p:3d}th percentile:      {result.equity_percentiles[p]:,.2f}")
    
    lines.extend([
        "",
        "--- DRAWDOWN DISTRIBUTION ---",
        f"Mean Max Drawdown:       {result.mean_max_drawdown:.2%}",
        f"Median Max Drawdown:     {result.median_max_drawdown:.2%}",
        "",
        "Drawdown Percentiles:",
    ])
    
    for p in DEFAULT_PERCENTILES:
        if p in result.drawdown_percentiles:
            lines.append(f"  {p:3d}th percentile:      {result.drawdown_percentiles[p]:.2%}")
    
    # Calculate average losing streak
    avg_losing_streak = sum(result.losing_streaks) / len(result.losing_streaks) if result.losing_streaks else 0
    max_losing_streak = max(result.losing_streaks) if result.losing_streaks else 0
    
    lines.extend([
        "",
        "--- STREAK ANALYSIS ---",
        f"Avg Longest Losing Streak:   {avg_losing_streak:.1f}",
        f"Max Losing Streak (all sims): {max_losing_streak}",
        "",
        "=" * 60,
    ])
    
    # Verdict
    lines.append("")
    lines.append("VERDICT")
    lines.append("=" * 60)
    
    # Assessment
    ruin_ok = result.probability_of_ruin < 0.05
    dd_ok = result.probability_drawdown_gt(0.30) < 0.20
    
    if ruin_ok:
        lines.append(f"✓ Ruin Risk: {result.probability_of_ruin:.2%} < 5%")
    else:
        lines.append(f"✗ Ruin Risk: {result.probability_of_ruin:.2%} >= 5% (HIGH RISK)")
    
    if dd_ok:
        lines.append(f"✓ P(DD>30%): {result.probability_drawdown_gt(0.30):.2%} < 20%")
    else:
        lines.append(f"✗ P(DD>30%): {result.probability_drawdown_gt(0.30):.2%} >= 20% (HIGH RISK)")
    
    # Expectancy check
    if result.median_final_equity > result.initial_balance:
        roi = (result.median_final_equity - result.initial_balance) / result.initial_balance
        lines.append(f"✓ Median ROI: +{roi:.2%}")
    else:
        loss = (result.initial_balance - result.median_final_equity) / result.initial_balance
        lines.append(f"✗ Median ROI: -{loss:.2%} (NEGATIVE EXPECTANCY)")
    
    lines.append("")
    if ruin_ok and dd_ok and result.median_final_equity > result.initial_balance:
        lines.append(">>> MONTE CARLO PASSED - Risk parameters acceptable")
    else:
        lines.append(">>> MONTE CARLO WARNING - Review risk parameters")
    
    lines.append("")
    lines.append("=" * 60)
    
    return "\n".join(lines)


def save_monte_carlo_report(
    result: MonteCarloResult,
    output_dir: str = "reports",
    prefix: str = "monte_carlo",
) -> str:
    """
    Save Monte Carlo report to files.
    
    Creates:
    - {prefix}_{timestamp}_summary.txt: Text summary
    - {prefix}_{timestamp}_results.json: Full results as JSON
    
    Args:
        result: MonteCarloResult to save
        output_dir: Directory for output files
        prefix: Filename prefix
        
    Returns:
        Path to summary file
    """
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Text summary
    summary = format_report(result)
    summary_path = path / f"{prefix}_{timestamp}_summary.txt"
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(summary)
    
    # JSON results
    json_path = path / f"{prefix}_{timestamp}_results.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result.to_dict(), f, indent=2)
    
    logger.info(f"Monte Carlo report saved to {summary_path}")
    
    return str(summary_path)


def run_monte_carlo_from_backtest(
    trades_json_path: str,
    n_sims: int = 10_000,
    n_trades: Optional[int] = None,
    initial_balance: float = 1000.0,
    risk_per_trade: float = 0.01,
    output_dir: str = "reports",
    save_report: bool = True,
) -> MonteCarloResult:
    """
    Run Monte Carlo simulation from backtest trades JSON file.
    
    Integration hook for v2 engine workflow.
    
    Args:
        trades_json_path: Path to backtest trades JSON file
        n_sims: Number of simulations
        n_trades: Trades per simulation (default: same as backtest)
        initial_balance: Starting equity
        risk_per_trade: Fraction of equity risked
        output_dir: Directory for report output
        save_report: Whether to save report files
        
    Returns:
        MonteCarloResult
    """
    # Load trades
    with open(trades_json_path, "r", encoding="utf-8") as f:
        trades = json.load(f)
    
    # Extract R-multiples
    returns_r = []
    for trade in trades:
        r_str = trade.get("pnl_r", "0")
        # Handle string format like "1.33" or "-1.00"
        r_val = float(r_str)
        returns_r.append(r_val)
    
    if not returns_r:
        raise ValueError(f"No valid trades found in {trades_json_path}")
    
    logger.info(f"Loaded {len(returns_r)} trades from {trades_json_path}")
    
    # Run simulation
    result = simulate_from_returns(
        returns_r=returns_r,
        n_sims=n_sims,
        n_trades=n_trades,
        initial_balance=initial_balance,
        risk_per_trade=risk_per_trade,
    )
    
    # Print report
    report_text = format_report(result)
    print(report_text)
    
    # Save if requested
    if save_report:
        save_monte_carlo_report(result, output_dir)
    
    return result
