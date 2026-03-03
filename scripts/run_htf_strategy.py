"""
Run HTF-Only Strategy Backtest

Strict 4H strategy with trade limiters.
Target: 50-100 trades with edge validation.
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.htf_strategy import HTFOnlyBacktest, HTFStrategyConfig
from src.backtest.report import generate_report, print_report
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Run HTF-Only strategy backtest"
    )
    
    parser.add_argument("--symbol", type=str, default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", type=str, default="4h")
    parser.add_argument("--days", type=int, default=730)
    parser.add_argument("--equity", type=float, default=10000)
    parser.add_argument("--risk", type=float, default=0.005)
    
    # Strategy params
    parser.add_argument("--z-long", type=float, default=-2.0, help="Z-score for LONG entry")
    parser.add_argument("--z-short", type=float, default=2.0, help="Z-score for SHORT entry")
    parser.add_argument("--ema-dist", type=float, default=0.5, help="Min EMA distance %")
    parser.add_argument("--cooldown", type=int, default=6, help="Cooldown candles after trade")
    
    parser.add_argument("--output", type=str, default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY HTF-ONLY STRATEGY BACKTEST")
    print("=" * 60)
    print(f"Symbol:      {args.symbol}")
    print(f"Timeframe:   {args.timeframe}")
    print(f"Period:      {start_date.date()} to {end_date.date()}")
    print(f"Equity:      ${args.equity:,.0f}")
    print(f"Risk/Trade:  {args.risk:.2%}")
    print("-" * 60)
    print("STRATEGY PARAMS:")
    print(f"  Z-Long:    {args.z_long}")
    print(f"  Z-Short:   {args.z_short}")
    print(f"  EMA Dist:  {args.ema_dist}%")
    print(f"  Cooldown:  {args.cooldown} candles")
    print("=" * 60)
    print()
    
    config = HTFStrategyConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal(str(args.equity)),
        risk_per_trade=Decimal(str(args.risk)),
        z_entry_long=args.z_long,
        z_entry_short=args.z_short,
        ema_distance_threshold=args.ema_dist,
        cooldown_candles=args.cooldown,
    )
    
    engine = HTFOnlyBacktest(config)
    metrics = engine.run(start_date, end_date)
    
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={
            "symbol": args.symbol,
            "timeframe": args.timeframe,
            "z_long": args.z_long,
            "z_short": args.z_short,
            "ema_dist": args.ema_dist,
            "cooldown": args.cooldown,
        },
        output_dir=args.output,
    )
    
    print_report(report)
    
    # Quick verdict
    print()
    print("=" * 60)
    print("EDGE VALIDATION CHECK")
    print("=" * 60)
    
    passed = []
    failed = []
    
    # Check targets from the analysis
    if 50 <= metrics.total_trades <= 100:
        passed.append(f"✓ Trades: {metrics.total_trades} (target: 50-100)")
    elif metrics.total_trades < 50:
        failed.append(f"⚠ Trades: {metrics.total_trades} (too few, need 50-100)")
    else:
        failed.append(f"⚠ Trades: {metrics.total_trades} (still too many)")
    
    if metrics.expectancy >= 0.1:
        passed.append(f"✓ Expectancy: {metrics.expectancy:.3f}R (target: >0.1R)")
    else:
        failed.append(f"✗ Expectancy: {metrics.expectancy:.3f}R (need >0.1R)")
    
    if metrics.profit_factor >= 1.2:
        passed.append(f"✓ Profit Factor: {metrics.profit_factor:.2f} (target: >1.2)")
    else:
        failed.append(f"✗ Profit Factor: {metrics.profit_factor:.2f} (need >1.2)")
    
    if metrics.max_drawdown_percent <= 0.15:
        passed.append(f"✓ Max DD: {metrics.max_drawdown_percent:.1%} (target: <15%)")
    else:
        failed.append(f"✗ Max DD: {metrics.max_drawdown_percent:.1%} (need <15%)")
    
    for p in passed:
        print(p)
    for f in failed:
        print(f)
    
    print()
    if not failed:
        print(">>> EDGE VALIDATED - Ready for LTF timing layer")
    elif len(failed) <= 1:
        print(">>> EDGE MARGINAL - Tune parameters")
    else:
        print(">>> NO EDGE FOUND - Strategy needs rework")
    print("=" * 60)


if __name__ == "__main__":
    main()
