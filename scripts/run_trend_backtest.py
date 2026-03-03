"""
Run Trend Following Backtest
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.trend_backtest import TrendFollowBacktest, TrendBacktestConfig
from src.strategies.trend_follow_strategy import TrendFollowConfig
from src.backtest.report import generate_report, print_report
from src.utils.logger import setup_logging, get_logger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--days", type=int, default=700)
    parser.add_argument("--ema-fast", type=int, default=20)
    parser.add_argument("--ema-slow", type=int, default=50)
    parser.add_argument("--pullback-ema", type=int, default=10)
    parser.add_argument("--sl-mult", type=float, default=1.5)
    parser.add_argument("--tp-mult", type=float, default=2.5)
    parser.add_argument("--output", default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY MODULE 2: TREND FOLLOWING")
    print("=" * 60)
    print(f"Period:      {start_date.date()} to {end_date.date()}")
    print(f"EMAs:        {args.ema_fast}/{args.ema_slow}/200")
    print(f"Pullback:    EMA{args.pullback_ema}")
    print(f"SL/TP:       {args.sl_mult}/{args.tp_mult} ATR")
    print("=" * 60)
    
    strat_config = TrendFollowConfig(
        ema_fast=args.ema_fast,
        ema_slow=args.ema_slow,
        pullback_ema=args.pullback_ema,
        sl_multiplier=args.sl_mult,
        tp_multiplier=args.tp_mult,
    )
    
    config = TrendBacktestConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal("10000"),
        strategy=strat_config,
    )
    
    engine = TrendFollowBacktest(config)
    metrics = engine.run(start_date, end_date)
    
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={"module": "TREND_FOLLOW"},
        output_dir=args.output,
    )
    
    print_report(report)
    
    print()
    print("=" * 60)
    print("MODULE 2 TARGETS")
    print("=" * 60)
    
    checks = []
    if metrics.total_trades >= 50:
        checks.append(("✓", f"Trades: {metrics.total_trades}"))
    else:
        checks.append(("⚠", f"Trades: {metrics.total_trades} (need more)"))
    
    if metrics.expectancy >= 0.1:
        checks.append(("✓", f"Expectancy: {metrics.expectancy:.3f}R"))
    else:
        checks.append(("✗", f"Expectancy: {metrics.expectancy:.3f}R (need >0.1R)"))
    
    if metrics.profit_factor >= 1.3:
        checks.append(("✓", f"PF: {metrics.profit_factor:.2f}"))
    else:
        checks.append(("✗", f"PF: {metrics.profit_factor:.2f} (need >1.3)"))
    
    if metrics.max_drawdown_percent <= 0.20:
        checks.append(("✓", f"DD: {metrics.max_drawdown_percent:.1%}"))
    else:
        checks.append(("✗", f"DD: {metrics.max_drawdown_percent:.1%}"))
    
    for icon, msg in checks:
        print(f"{icon} {msg}")
    
    passed = sum(1 for c in checks if c[0] == "✓")
    if passed >= 3:
        print("\n>>> MODULE 2 VALIDATED")
    else:
        print("\n>>> MODULE 2 NEEDS WORK")
    print("=" * 60)


if __name__ == "__main__":
    main()
