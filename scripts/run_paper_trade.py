"""
Run Paper Trading Simulation

Simulates paper trading with realistic conditions.
"""

import argparse
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.trading.paper_trader import PaperTrader, PaperConfig
from src.strategies.trend_follow_strategy import TrendFollowConfig
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Run paper trading simulation")
    
    parser.add_argument("--balance", type=float, default=2000, help="Starting balance")
    parser.add_argument("--risk", type=float, default=0.0025, help="Risk per trade (0.25% = 0.0025)")
    parser.add_argument("--max-dd", type=float, default=0.05, help="Max drawdown (5% = 0.05)")
    parser.add_argument("--leverage", type=int, default=10, help="Futures leverage")
    parser.add_argument("--days", type=int, default=30, help="Simulation days")
    parser.add_argument("--max-trades", type=int, default=50, help="Max trades")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    print("=" * 70)
    print("ANTIGRAVITY PAPER TRADING")
    print("=" * 70)
    print()
    print("SETTINGS:")
    print(f"  Balance:     ${args.balance:,.0f}")
    print(f"  Leverage:    {args.leverage}x")
    print(f"  Risk/Trade:  {args.risk:.2%} = ${args.balance * args.risk:.2f}")
    print(f"  Max DD:      {args.max_dd:.0%} = ${args.balance * args.max_dd:.2f}")
    print(f"  Duration:    {args.days} days or {args.max_trades} trades")
    print()
    print("SIMULATION FEATURES:")
    print("  - Exchange fees (0.06% taker)")
    print("  - Slippage (0.05%)")
    print("  - Real position sizing")
    print("=" * 70)
    print()
    
    strategy_config = TrendFollowConfig(
        ema_fast=20,
        ema_slow=50,
        pullback_ema=8,
        sl_multiplier=1.3,
        tp_multiplier=2.5,
    )
    
    config = PaperConfig(
        starting_balance=Decimal(str(args.balance)),
        risk_per_trade=Decimal(str(args.risk)),
        max_drawdown_pct=args.max_dd,
        leverage=args.leverage,
        max_trades=args.max_trades,
        max_days=args.days,
        strategy=strategy_config,
    )
    
    trader = PaperTrader(config)
    summary = trader.run(days=args.days)
    
    if "error" in summary:
        print(f"ERROR: {summary['error']}")
        return
    
    # Print results
    print()
    print("=" * 70)
    print("PAPER TRADING RESULTS")
    print("=" * 70)
    
    print(f"\n--- ACCOUNT ---")
    print(f"Start:  ${summary['start_balance']:,.2f}")
    print(f"End:    ${summary['end_balance']:,.2f}")
    print(f"PnL:    ${summary['total_pnl']:+,.2f} ({summary['total_pnl_pct']:+.2f}%)")
    
    print(f"\n--- TRADES ---")
    print(f"Total:  {summary['total_trades']}")
    print(f"Wins:   {summary['wins']}")
    print(f"Losses: {summary['losses']}")
    print(f"Win %:  {summary['win_rate']:.1%}")
    
    print(f"\n--- PERFORMANCE ---")
    print(f"Expectancy:   {summary['expectancy_r']:.3f}R")
    print(f"Avg Win:      ${summary['avg_win']:+.2f}")
    print(f"Avg Loss:     ${summary['avg_loss']:.2f}")
    print(f"Max DD:       ${summary['max_drawdown']:.2f} ({summary['max_drawdown_pct']:.1%})")
    
    print(f"\n--- COSTS ---")
    print(f"Total Fees:     ${summary['total_fees']:.2f}")
    print(f"Total Slippage: ${summary['total_slippage']:.2f}")
    
    if summary['halted']:
        print(f"\n!!! HALTED: {summary['halt_reason']} !!!")
    
    # Validation
    print()
    print("=" * 70)
    print("VALIDATION")
    print("=" * 70)
    
    checks = []
    
    if summary['total_trades'] >= 30:
        checks.append(("OK", f"Trades: {summary['total_trades']} (>=30)"))
    else:
        checks.append(("!!", f"Trades: {summary['total_trades']} (need more)"))
    
    if summary['expectancy_r'] >= 0.05:
        checks.append(("OK", f"Expectancy: {summary['expectancy_r']:.3f}R (>=0.05R)"))
    else:
        checks.append(("XX", f"Expectancy: {summary['expectancy_r']:.3f}R (need >=0.05R)"))
    
    if summary['max_drawdown_pct'] <= args.max_dd:
        checks.append(("OK", f"Max DD: {summary['max_drawdown_pct']:.1%} (<={args.max_dd:.0%})"))
    else:
        checks.append(("XX", f"Max DD: {summary['max_drawdown_pct']:.1%} breached limit"))
    
    if not summary['halted']:
        checks.append(("OK", "No halt triggered"))
    else:
        checks.append(("!!", f"Halted: {summary['halt_reason']}"))
    
    for icon, msg in checks:
        print(f"[{icon}] {msg}")
    
    passed = sum(1 for c in checks if c[0] == "OK")
    
    print()
    if passed == 4:
        print(">>> PAPER TRADE PASSED - Ready for live (small)")
    elif passed >= 3:
        print(">>> PAPER TRADE MARGINAL - Extend test period")
    else:
        print(">>> PAPER TRADE FAILED - Review strategy")
    print("=" * 70)


if __name__ == "__main__":
    main()
