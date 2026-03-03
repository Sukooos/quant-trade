"""
Run Portfolio Backtest

Runs both modules together with proper analysis.
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.portfolio_backtest import PortfolioBacktest, PortfolioConfig
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Run portfolio backtest")
    
    parser.add_argument("--symbol", default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--days", type=int, default=700)
    parser.add_argument("--equity", type=float, default=10000)
    
    # Allocation
    parser.add_argument("--m1-alloc", type=float, default=0.3, help="Module 1 allocation")
    parser.add_argument("--m2-alloc", type=float, default=0.7, help="Module 2 allocation")
    
    # Enable/disable
    parser.add_argument("--disable-m1", action="store_true")
    parser.add_argument("--disable-m2", action="store_true")
    
    parser.add_argument("--output", default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 70)
    print("ANTIGRAVITY PORTFOLIO BACKTEST")
    print("=" * 70)
    print(f"Period:      {start_date.date()} to {end_date.date()}")
    print(f"Equity:      ${args.equity:,.0f}")
    print("-" * 70)
    print("ALLOCATION:")
    print(f"  Module 1 (Mean Reversion): {args.m1_alloc:.0%} {'[DISABLED]' if args.disable_m1 else ''}")
    print(f"  Module 2 (Trend Follow):   {args.m2_alloc:.0%} {'[DISABLED]' if args.disable_m2 else ''}")
    print("=" * 70)
    print()
    
    config = PortfolioConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal(str(args.equity)),
        module1_allocation=args.m1_alloc,
        module2_allocation=args.m2_alloc,
        module1_enabled=not args.disable_m1,
        module2_enabled=not args.disable_m2,
    )
    
    engine = PortfolioBacktest(config)
    metrics = engine.run(start_date, end_date)
    
    # Print results
    print()
    print("=" * 70)
    print("PORTFOLIO RESULTS")
    print("=" * 70)
    
    print(f"\n--- TRADES ---")
    print(f"Total:    {metrics.total_trades}")
    print(f"Module 1: {metrics.module1_trades}")
    print(f"Module 2: {metrics.module2_trades}")
    
    print(f"\n--- PnL ---")
    print(f"Total PnL:     ${float(metrics.total_pnl):,.2f} ({metrics.total_pnl_percent:.2f}%)")
    
    print(f"\n--- PORTFOLIO METRICS ---")
    print(f"Expectancy:    {metrics.portfolio_expectancy:.3f}R")
    print(f"Profit Factor: {metrics.portfolio_pf:.2f}")
    print(f"Max Drawdown:  ${float(metrics.portfolio_max_dd):,.2f} ({metrics.portfolio_max_dd_percent:.1%})")
    
    print(f"\n--- CORRELATION ANALYSIS ---")
    print(f"Module Correlation: {metrics.correlation:.3f}")
    if metrics.correlation < 0.3:
        print("  -> LOW correlation = Good diversification")
    elif metrics.correlation < 0.6:
        print("  -> MODERATE correlation = Some overlap")
    else:
        print("  -> HIGH correlation = Poor diversification")
    
    print(f"\nConcurrent Loss Days: {metrics.concurrent_losses}")
    print(f"Max Concurrent Streak: {metrics.max_concurrent_loss_streak}")
    
    # Portfolio validation
    print()
    print("=" * 70)
    print("PORTFOLIO VALIDATION")
    print("=" * 70)
    
    checks = []
    
    if metrics.total_trades >= 100:
        checks.append(("✓", f"Trades: {metrics.total_trades} (≥100)"))
    else:
        checks.append(("⚠", f"Trades: {metrics.total_trades} (want ≥100)"))
    
    if metrics.portfolio_expectancy >= 0.1:
        checks.append(("✓", f"Expectancy: {metrics.portfolio_expectancy:.3f}R (≥0.1R)"))
    else:
        checks.append(("✗", f"Expectancy: {metrics.portfolio_expectancy:.3f}R (need ≥0.1R)"))
    
    if metrics.portfolio_pf >= 1.2:
        checks.append(("✓", f"Profit Factor: {metrics.portfolio_pf:.2f} (≥1.2)"))
    else:
        checks.append(("✗", f"Profit Factor: {metrics.portfolio_pf:.2f} (need ≥1.2)"))
    
    if metrics.portfolio_max_dd_percent <= 0.15:
        checks.append(("✓", f"Max DD: {metrics.portfolio_max_dd_percent:.1%} (≤15%)"))
    else:
        checks.append(("✗", f"Max DD: {metrics.portfolio_max_dd_percent:.1%} (need ≤15%)"))
    
    if metrics.correlation < 0.5:
        checks.append(("✓", f"Correlation: {metrics.correlation:.2f} (<0.5)"))
    else:
        checks.append(("⚠", f"Correlation: {metrics.correlation:.2f} (high)"))
    
    for icon, msg in checks:
        print(f"{icon} {msg}")
    
    passed = sum(1 for c in checks if c[0] == "✓")
    
    print()
    if passed >= 4:
        print(">>> PORTFOLIO VALIDATED ✓ - Ready for paper trading")
    elif passed >= 3:
        print(">>> PORTFOLIO MARGINAL - Adjust allocation")
    else:
        print(">>> PORTFOLIO NEEDS WORK")
    print("=" * 70)
    
    # Export
    export_path = engine.export_report(args.output)
    print(f"\nReport saved: {export_path}")


if __name__ == "__main__":
    main()
