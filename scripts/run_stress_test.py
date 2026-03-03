"""
Monte Carlo Stress Test

Compare parametric vs empirical simulations across various parameter combinations.
"""

import sys
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.monte_carlo import (
    simulate_from_returns,
    simulate_from_params,
    MonteCarloResult,
)
from src.utils.logger import setup_logging

setup_logging("WARNING")  # Quiet logging for cleaner output


def load_r_returns(trades_json_path: str) -> list[float]:
    """Load R-multiples from backtest trades JSON."""
    with open(trades_json_path, "r", encoding="utf-8") as f:
        trades = json.load(f)
    return [float(t["pnl_r"]) for t in trades]


def calculate_stats(returns: list[float]) -> dict:
    """Calculate win rate and avg R from returns."""
    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r <= 0]
    win_rate = len(wins) / len(returns) if returns else 0
    avg_win_r = sum(wins) / len(wins) if wins else 0
    avg_loss_r = sum(losses) / len(losses) if losses else -1
    rr = abs(avg_win_r / avg_loss_r) if avg_loss_r != 0 else 0
    return {
        "win_rate": win_rate,
        "avg_win_r": avg_win_r,
        "avg_loss_r": avg_loss_r,
        "rr": rr,
        "n_trades": len(returns),
    }


def run_stress_test(
    returns: list[float],
    base_win_rate: float,
    base_rr: float,
    n_sims: int = 5000,
    n_trades: int = 200,
    max_dd_cap: float = 0.25,
):
    """Run comprehensive stress test."""
    
    print("=" * 80)
    print("MONTE CARLO STRESS TEST")
    print("=" * 80)
    print()
    
    # Base stats
    stats = calculate_stats(returns)
    print("EMPIRICAL DATA (from backtest)")
    print("-" * 40)
    print(f"  Trades:      {stats['n_trades']}")
    print(f"  Win Rate:    {stats['win_rate']:.1%}")
    print(f"  Avg Win R:   {stats['avg_win_r']:.2f}")
    print(f"  Avg Loss R:  {stats['avg_loss_r']:.2f}")
    print(f"  R:R Ratio:   {stats['rr']:.2f}")
    print()
    
    # Stress test parameters
    win_rate_variations = [-0.05, 0, +0.05]  # ±5%
    rr_variations = [-0.5, 0, +0.5]  # ±0.5
    risk_levels = [0.01, 0.02]  # 1% vs 2%
    
    results = []
    
    # =========================================================================
    # SECTION 1: PARAMETRIC STRESS TEST
    # =========================================================================
    print("=" * 80)
    print("SECTION 1: PARAMETRIC STRESS TEST (Win Rate ±5%, RR ±0.5)")
    print("=" * 80)
    print()
    
    header = f"{'WinRate':>8} {'RR':>6} {'Risk%':>6} | {'P(Ruin)':>8} {'P(DD>25%)':>10} {'Med.Eq':>10} {'Med.DD':>8} {'MaxStreak':>10}"
    print(header)
    print("-" * len(header))
    
    for wr_delta in win_rate_variations:
        for rr_delta in rr_variations:
            for risk in risk_levels:
                wr = max(0.01, min(0.99, base_win_rate + wr_delta))
                rr = max(0.5, base_rr + rr_delta)
                
                result = simulate_from_params(
                    win_rate=wr,
                    reward_risk=rr,
                    n_trades=n_trades,
                    n_sims=n_sims,
                    initial_balance=10000.0,
                    risk_per_trade=risk,
                    ruin_threshold=2000.0,
                    seed=42,
                )
                
                p_ruin = result.probability_of_ruin
                p_dd25 = result.probability_drawdown_gt(max_dd_cap)
                med_eq = result.median_final_equity
                med_dd = result.median_max_drawdown
                max_streak = max(result.losing_streaks)
                
                results.append({
                    "type": "parametric",
                    "win_rate": wr,
                    "rr": rr,
                    "risk": risk,
                    "p_ruin": p_ruin,
                    "p_dd_cap": p_dd25,
                    "median_equity": med_eq,
                    "median_dd": med_dd,
                })
                
                # Highlight dangerous scenarios
                flag = ""
                if p_ruin > 0.05:
                    flag = " ⚠️ HIGH RUIN"
                elif p_dd25 > 0.30:
                    flag = " ⚠️ HIGH DD"
                
                print(f"{wr:>7.1%} {rr:>6.1f} {risk:>5.1%} | {p_ruin:>7.2%} {p_dd25:>9.2%} {med_eq:>10,.0f} {med_dd:>7.1%} {max_streak:>10}{flag}")
    
    print()
    
    # =========================================================================
    # SECTION 2: EMPIRICAL vs PARAMETRIC COMPARISON
    # =========================================================================
    print("=" * 80)
    print("SECTION 2: EMPIRICAL vs PARAMETRIC COMPARISON")
    print("=" * 80)
    print()
    
    comparison_header = f"{'Mode':>12} {'Risk%':>6} | {'P(Ruin)':>8} {'P(DD>25%)':>10} {'Med.Eq':>10} {'Med.DD':>8} {'5th%Eq':>10} {'95th%Eq':>10}"
    print(comparison_header)
    print("-" * len(comparison_header))
    
    for risk in risk_levels:
        # Empirical (resampling from real data)
        emp_result = simulate_from_returns(
            returns_r=returns,
            n_sims=n_sims,
            n_trades=n_trades,
            initial_balance=10000.0,
            risk_per_trade=risk,
            ruin_threshold=2000.0,
            seed=42,
        )
        
        # Parametric (using calculated win rate and RR)
        param_result = simulate_from_params(
            win_rate=stats["win_rate"],
            reward_risk=stats["rr"],
            loss_r=-1.0,
            n_trades=n_trades,
            n_sims=n_sims,
            initial_balance=10000.0,
            risk_per_trade=risk,
            ruin_threshold=2000.0,
            seed=42,
        )
        
        for label, res in [("Empirical", emp_result), ("Parametric", param_result)]:
            p_ruin = res.probability_of_ruin
            p_dd25 = res.probability_drawdown_gt(max_dd_cap)
            med_eq = res.median_final_equity
            med_dd = res.median_max_drawdown
            p5_eq = res.equity_percentiles.get(5, 0)
            p95_eq = res.equity_percentiles.get(95, 0)
            
            print(f"{label:>12} {risk:>5.1%} | {p_ruin:>7.2%} {p_dd25:>9.2%} {med_eq:>10,.0f} {med_dd:>7.1%} {p5_eq:>10,.0f} {p95_eq:>10,.0f}")
        
        print("-" * len(comparison_header))
    
    print()
    
    # =========================================================================
    # SECTION 3: EQUITY-BASED STOP (Max DD Cap Analysis)
    # =========================================================================
    print("=" * 80)
    print("SECTION 3: MAX DRAWDOWN CAP ANALYSIS (Stop Trading if DD > X%)")
    print("=" * 80)
    print()
    
    dd_caps = [0.15, 0.20, 0.25, 0.30, 0.40]
    
    print("If you STOP TRADING when drawdown exceeds threshold:")
    print()
    dd_header = f"{'DD Cap':>8} | {'P(Triggered)':>12} {'at 1% risk':>12} | {'P(Triggered)':>12} {'at 2% risk':>12}"
    print(dd_header)
    print("-" * len(dd_header))
    
    for cap in dd_caps:
        # Using empirical data
        res_1pct = simulate_from_returns(
            returns_r=returns,
            n_sims=n_sims,
            n_trades=n_trades,
            initial_balance=10000.0,
            risk_per_trade=0.01,
            seed=42,
        )
        res_2pct = simulate_from_returns(
            returns_r=returns,
            n_sims=n_sims,
            n_trades=n_trades,
            initial_balance=10000.0,
            risk_per_trade=0.02,
            seed=42,
        )
        
        p_trigger_1 = res_1pct.probability_drawdown_gt(cap)
        p_trigger_2 = res_2pct.probability_drawdown_gt(cap)
        
        print(f"{cap:>7.0%} | {p_trigger_1:>11.2%}              | {p_trigger_2:>11.2%}")
    
    print()
    print("Recommendation: Set DD cap where P(Triggered) is acceptable (e.g., <10%)")
    print()
    
    # =========================================================================
    # SECTION 4: RISK COMPARISON SUMMARY
    # =========================================================================
    print("=" * 80)
    print("SECTION 4: RISK COMPARISON SUMMARY (1% vs 2% Risk)")
    print("=" * 80)
    print()
    
    print("Using EMPIRICAL data with n_trades=200:")
    print()
    
    for risk in [0.01, 0.02]:
        res = simulate_from_returns(
            returns_r=returns,
            n_sims=n_sims,
            n_trades=n_trades,
            initial_balance=10000.0,
            risk_per_trade=risk,
            seed=42,
        )
        
        print(f"Risk per Trade: {risk:.0%}")
        print(f"  Probability of Ruin:     {res.probability_of_ruin:.2%}")
        print(f"  P(Drawdown > 25%):       {res.probability_drawdown_gt(0.25):.2%}")
        print(f"  P(Drawdown > 50%):       {res.probability_drawdown_gt(0.50):.2%}")
        print(f"  Median Final Equity:     {res.median_final_equity:,.0f}")
        print(f"  Median Max Drawdown:     {res.median_max_drawdown:.1%}")
        print(f"  5th Percentile Equity:   {res.equity_percentiles[5]:,.0f}")
        print(f"  95th Percentile Equity:  {res.equity_percentiles[95]:,.0f}")
        print(f"  Max Losing Streak:       {max(res.losing_streaks)}")
        print()
    
    # =========================================================================
    # FINAL VERDICT
    # =========================================================================
    print("=" * 80)
    print("STRESS TEST VERDICT")
    print("=" * 80)
    print()
    
    # Find worst case scenarios
    worst_parametric = max(
        [r for r in results if r["type"] == "parametric"],
        key=lambda x: x["p_dd_cap"]
    )
    
    print("Worst Case Scenario (Parametric):")
    print(f"  Win Rate: {worst_parametric['win_rate']:.1%}, RR: {worst_parametric['rr']:.1f}, Risk: {worst_parametric['risk']:.0%}")
    print(f"  P(Ruin): {worst_parametric['p_ruin']:.2%}")
    print(f"  P(DD>{max_dd_cap:.0%}): {worst_parametric['p_dd_cap']:.2%}")
    print()
    
    # Recommendations
    print("RECOMMENDATIONS:")
    
    # Check if 1% is safe
    res_1pct = simulate_from_returns(returns_r=returns, n_sims=n_sims, n_trades=n_trades, 
                                      initial_balance=10000.0, risk_per_trade=0.01, seed=42)
    res_2pct = simulate_from_returns(returns_r=returns, n_sims=n_sims, n_trades=n_trades,
                                      initial_balance=10000.0, risk_per_trade=0.02, seed=42)
    
    if res_1pct.probability_drawdown_gt(0.25) < 0.10:
        print("  ✓ 1% risk per trade: ACCEPTABLE (P(DD>25%) < 10%)")
    else:
        print("  ✗ 1% risk per trade: RISKY (P(DD>25%) >= 10%)")
    
    if res_2pct.probability_drawdown_gt(0.25) < 0.10:
        print("  ✓ 2% risk per trade: ACCEPTABLE (P(DD>25%) < 10%)")
    else:
        print("  ✗ 2% risk per trade: RISKY (P(DD>25%) >= 10%)")
    
    # DD cap recommendation
    for cap in [0.20, 0.25, 0.30]:
        if res_1pct.probability_drawdown_gt(cap) < 0.05:
            print(f"  → Suggested DD cap for 1% risk: {cap:.0%}")
            break
    
    print()
    print("=" * 80)


def main():
    # Load real R-returns from backtest
    trades_file = "reports/backtest_20251226_152628_trades.json"
    
    print(f"Loading trades from: {trades_file}")
    print()
    
    try:
        returns = load_r_returns(trades_file)
    except FileNotFoundError:
        print(f"Error: Trades file not found: {trades_file}")
        print("Using sample data instead...")
        # Fallback sample data
        returns = [1.33, -1.0, 1.33, -1.0, -1.0, 1.33, -1.0, 2.0, -1.0, 1.5,
                   -1.0, -1.0, 1.33, -1.0, 1.33, -1.0, -1.0, -1.0, 1.33, 1.0]
    
    stats = calculate_stats(returns)
    
    run_stress_test(
        returns=returns,
        base_win_rate=stats["win_rate"],
        base_rr=stats["rr"],
        n_sims=5000,
        n_trades=200,
        max_dd_cap=0.25,
    )


if __name__ == "__main__":
    main()
