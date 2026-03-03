"""
Run Monte Carlo Risk Simulation

Simulate portfolio outcomes using resampling from backtest trades
or parametric generation.
"""

import argparse
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.monte_carlo import (
    simulate_from_returns,
    simulate_from_params,
    format_report,
    save_monte_carlo_report,
    run_monte_carlo_from_backtest,
)
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Run Monte Carlo risk simulation"
    )
    
    # Mode selection
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--trades-file",
        type=str,
        help="Path to backtest trades JSON file (uses R-multiples)",
    )
    mode_group.add_argument(
        "--parametric",
        action="store_true",
        help="Use parametric mode (requires --win-rate and --rr)",
    )
    
    # Parametric mode parameters
    parser.add_argument(
        "--win-rate",
        type=float,
        help="Win rate as decimal (0.0-1.0), required for parametric mode",
    )
    parser.add_argument(
        "--rr",
        type=float,
        help="Reward:Risk ratio (e.g., 2.0 for 2:1), required for parametric mode",
    )
    parser.add_argument(
        "--loss-r",
        type=float,
        default=-1.0,
        help="R-multiple for losing trades (default: -1.0)",
    )
    
    # Simulation parameters
    parser.add_argument(
        "--n-sims",
        type=int,
        default=10000,
        help="Number of simulations (default: 10,000)",
    )
    parser.add_argument(
        "--n-trades",
        type=int,
        default=None,
        help="Trades per simulation (default: from trades file or 100)",
    )
    parser.add_argument(
        "--initial-balance",
        type=float,
        default=10000.0,
        help="Starting equity (default: 10,000)",
    )
    parser.add_argument(
        "--risk-per-trade",
        type=float,
        default=0.01,
        help="Risk per trade as decimal (default: 0.01 = 1%%)",
    )
    parser.add_argument(
        "--ruin-threshold",
        type=float,
        default=None,
        help="Equity level considered ruin (default: 20%% of initial)",
    )
    parser.add_argument(
        "--fee-rate",
        type=float,
        default=0.0,
        help="Fee rate as decimal (default: 0.0)",
    )
    parser.add_argument(
        "--slippage-r",
        type=float,
        default=0.0,
        help="Slippage as R-multiple deduction (default: 0.0)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed for reproducibility",
    )
    
    # Output
    parser.add_argument(
        "--output",
        type=str,
        default="reports",
        help="Output directory for report files (default: reports)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Don't save report files (print only)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    log_level = "DEBUG" if args.verbose else "INFO"
    setup_logging(log_level)
    
    print("=" * 60)
    print("MONTE CARLO RISK SIMULATION")
    print("=" * 60)
    
    try:
        if args.trades_file:
            # Mode: From backtest trades
            print(f"Mode:           From Backtest Trades")
            print(f"Trades File:    {args.trades_file}")
            print(f"Simulations:    {args.n_sims:,}")
            print(f"Initial Equity: {args.initial_balance:,.2f}")
            print(f"Risk/Trade:     {args.risk_per_trade:.2%}")
            print("=" * 60)
            print()
            
            result = run_monte_carlo_from_backtest(
                trades_json_path=args.trades_file,
                n_sims=args.n_sims,
                n_trades=args.n_trades,
                initial_balance=args.initial_balance,
                risk_per_trade=args.risk_per_trade,
                output_dir=args.output,
                save_report=not args.no_save,
            )
            
        else:
            # Mode: Parametric
            if args.win_rate is None or args.rr is None:
                parser.error("--parametric requires --win-rate and --rr")
            
            n_trades = args.n_trades if args.n_trades else 100
            
            print(f"Mode:           Parametric")
            print(f"Win Rate:       {args.win_rate:.1%}")
            print(f"Reward:Risk:    {args.rr:.1f}:1")
            print(f"Loss R:         {args.loss_r:.2f}")
            print(f"Simulations:    {args.n_sims:,}")
            print(f"Trades/Sim:     {n_trades:,}")
            print(f"Initial Equity: {args.initial_balance:,.2f}")
            print(f"Risk/Trade:     {args.risk_per_trade:.2%}")
            print("=" * 60)
            print()
            
            result = simulate_from_params(
                win_rate=args.win_rate,
                reward_risk=args.rr,
                loss_r=args.loss_r,
                n_trades=n_trades,
                n_sims=args.n_sims,
                initial_balance=args.initial_balance,
                risk_per_trade=args.risk_per_trade,
                ruin_threshold=args.ruin_threshold,
                fee_rate=args.fee_rate,
                slippage_r=args.slippage_r,
                seed=args.seed,
            )
            
            # Print report
            report_text = format_report(result)
            print(report_text)
            
            # Save if requested
            if not args.no_save:
                save_monte_carlo_report(result, args.output)
                print(f"\nReport saved to {args.output}/")
        
    except FileNotFoundError as e:
        print(f"Error: File not found - {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except Exception as e:
        logger.exception("Unexpected error")
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
