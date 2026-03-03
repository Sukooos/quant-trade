"""
Run Spot Paper Trading

Long-only spot trading simulation.
"""

import argparse
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.trading.spot_trader import SpotPaperTrader, SpotConfig
from src.strategies.trend_follow_strategy import TrendFollowConfig
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Run spot paper trading")
    
    parser.add_argument("--balance", type=float, default=100, help="Starting USDT balance")
    parser.add_argument("--risk", type=float, default=0.02, help="% of balance per trade (2% = 0.02)")
    parser.add_argument("--max-dd", type=float, default=0.10, help="Max drawdown (10% = 0.10)")
    parser.add_argument("--days", type=int, default=180, help="Simulation days")
    parser.add_argument("--max-trades", type=int, default=50, help="Max trades")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    print("=" * 70)
    print("ANTIGRAVITY SPOT PAPER TRADING")
    print("=" * 70)
    print()
    print("SETTINGS:")
    print(f"  Balance:     ${args.balance:,.2f} USDT")
    print(f"  Risk/Trade:  {args.risk:.0%} = ${args.balance * args.risk:.2f}")
    print(f"  Max DD:      {args.max_dd:.0%} = ${args.balance * args.max_dd:.2f}")
    print(f"  Mode:        SPOT (Long Only, No Leverage)")
    print(f"  Duration:    {args.days} days or {args.max_trades} trades")
    print()
    print("FEES:")
    print("  - Taker: 0.1%")
    print("  - Slippage: 0.1%")
    print("=" * 70)
    print()
    
    strategy_config = TrendFollowConfig(
        ema_fast=20,
        ema_slow=50,
        pullback_ema=8,
        sl_multiplier=1.3,
        tp_multiplier=2.5,
    )
    
    config = SpotConfig(
        starting_balance=Decimal(str(args.balance)),
        risk_per_trade=Decimal(str(args.risk)),
        max_drawdown_pct=args.max_dd,
        max_trades=args.max_trades,
        strategy=strategy_config,
    )
    
    trader = SpotPaperTrader(config)
    summary = trader.run(days=args.days)
    
    if "error" in summary:
        print(f"ERROR: {summary['error']}")
        return
    
    # Print results
    print()
    print("=" * 70)
    print("SPOT TRADING RESULTS")
    print("=" * 70)
    
    print(f"\n--- ACCOUNT ---")
    print(f"Start:  ${summary['start_balance']:,.2f}")
    print(f"End:    ${summary['end_balance']:,.2f}")
    print(f"Return: {summary['total_return_pct']:+.2f}%")
    
    print(f"\n--- TRADES ---")
    print(f"Total:  {summary['total_trades']}")
    print(f"Wins:   {summary['wins']}")
    print(f"Losses: {summary['losses']}")
    print(f"Win %:  {summary['win_rate']:.1%}")
    
    print(f"\n--- PERFORMANCE ---")
    print(f"Avg Win:  {summary['avg_win_pct']:+.2f}%")
    print(f"Avg Loss: {summary['avg_loss_pct']:.2f}%")
    print(f"Max DD:   ${summary['max_drawdown']:.2f} ({summary['max_drawdown_pct']:.1%})")
    
    print(f"\n--- COSTS ---")
    print(f"Total Fees: ${summary['total_fees']:.2f}")
    
    if summary['halted']:
        print(f"\n!!! HALTED: {summary['halt_reason']} !!!")
    
    # Validation
    print()
    print("=" * 70)
    print("VALIDATION")
    print("=" * 70)
    
    checks = []
    
    if summary['total_trades'] >= 20:
        checks.append(("OK", f"Trades: {summary['total_trades']} (>=20)"))
    else:
        checks.append(("!!", f"Trades: {summary['total_trades']} (need more)"))
    
    if summary['total_return_pct'] > 0:
        checks.append(("OK", f"Return: {summary['total_return_pct']:+.2f}% (profitable)"))
    else:
        checks.append(("XX", f"Return: {summary['total_return_pct']:.2f}% (loss)"))
    
    if summary['max_drawdown_pct'] <= args.max_dd:
        checks.append(("OK", f"Max DD: {summary['max_drawdown_pct']:.1%} (<={args.max_dd:.0%})"))
    else:
        checks.append(("XX", f"Max DD: {summary['max_drawdown_pct']:.1%} breached"))
    
    if not summary['halted']:
        checks.append(("OK", "No halt"))
    else:
        checks.append(("!!", f"Halted: {summary['halt_reason']}"))
    
    for icon, msg in checks:
        print(f"[{icon}] {msg}")
    
    passed = sum(1 for c in checks if c[0] == "OK")
    
    print()
    if passed == 4:
        print(">>> SPOT PAPER TRADE PASSED")
    elif passed >= 3:
        print(">>> SPOT PAPER TRADE MARGINAL")
    else:
        print(">>> SPOT PAPER TRADE FAILED")
    print("=" * 70)


if __name__ == "__main__":
    main()
