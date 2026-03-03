"""
Run Momentum/Breakout Strategy Backtest
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.momentum_backtest import MomentumBacktest, MomentumBacktestConfig
from src.strategies.momentum_strategy import MomentumConfig
from src.backtest.report import generate_report, print_report
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Run momentum strategy backtest")
    
    parser.add_argument("--symbol", default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--days", type=int, default=700)
    parser.add_argument("--equity", type=float, default=10000)
    
    # Strategy params
    parser.add_argument("--donchian", type=int, default=20, help="Donchian period")
    parser.add_argument("--volume-threshold", type=float, default=1.5, help="Volume spike threshold")
    parser.add_argument("--sl-mult", type=float, default=2.0, help="SL multiplier")
    parser.add_argument("--tp-mult", type=float, default=3.0, help="TP multiplier")
    
    parser.add_argument("--output", default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY MODULE 2: MOMENTUM/BREAKOUT")
    print("=" * 60)
    print(f"Symbol:      {args.symbol}")
    print(f"Period:      {start_date.date()} to {end_date.date()}")
    print("-" * 60)
    print("STRATEGY PARAMS:")
    print(f"  Donchian:  {args.donchian} periods")
    print(f"  Volume:    >{args.volume_threshold}x average")
    print(f"  SL/TP:     {args.sl_mult} / {args.tp_mult} ATR")
    print("=" * 60)
    print()
    
    strategy_config = MomentumConfig(
        donchian_period=args.donchian,
        volume_threshold=args.volume_threshold,
        sl_multiplier=args.sl_mult,
        tp_multiplier=args.tp_mult,
    )
    
    config = MomentumBacktestConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal(str(args.equity)),
        strategy=strategy_config,
    )
    
    engine = MomentumBacktest(config)
    metrics = engine.run(start_date, end_date)
    
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={
            "module": "MOMENTUM",
            "donchian": args.donchian,
            "volume_threshold": args.volume_threshold,
        },
        output_dir=args.output,
    )
    
    print_report(report)
    
    # Module 2 targets
    print()
    print("=" * 60)
    print("MODULE 2 TARGETS")
    print("=" * 60)
    
    checks = []
    
    if metrics.total_trades >= 50:
        checks.append(("✓", f"Trades: {metrics.total_trades} (target: ~100)"))
    else:
        checks.append(("⚠", f"Trades: {metrics.total_trades} (need more)"))
    
    if metrics.expectancy >= 0.1:
        checks.append(("✓", f"Expectancy: {metrics.expectancy:.3f}R (>0.1R)"))
    else:
        checks.append(("✗", f"Expectancy: {metrics.expectancy:.3f}R (need >0.1R)"))
    
    if metrics.profit_factor >= 1.3:
        checks.append(("✓", f"PF: {metrics.profit_factor:.2f} (>1.3)"))
    else:
        checks.append(("✗", f"PF: {metrics.profit_factor:.2f} (need >1.3)"))
    
    if metrics.max_drawdown_percent <= 0.20:
        checks.append(("✓", f"DD: {metrics.max_drawdown_percent:.1%} (<20%)"))
    else:
        checks.append(("✗", f"DD: {metrics.max_drawdown_percent:.1%} (need <20%)"))
    
    for icon, msg in checks:
        print(f"{icon} {msg}")
    
    passed = sum(1 for c in checks if c[0] == "✓")
    print()
    if passed == 4:
        print(">>> MODULE 2 VALIDATED - Ready for portfolio")
    elif passed >= 3:
        print(">>> MODULE 2 MARGINAL - Tune parameters")
    else:
        print(">>> MODULE 2 NEEDS WORK")
    print("=" * 60)


if __name__ == "__main__":
    main()
