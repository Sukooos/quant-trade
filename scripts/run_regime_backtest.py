"""
Run Regime-Filtered Strategy Backtest
"""

import argparse
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.regime_strategy import RegimeFilterBacktest, RegimeStrategyConfig
from src.backtest.report import generate_report, print_report
from src.engines.regime_detector import MarketRegime
from src.utils.logger import setup_logging, get_logger


logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Run regime-filtered backtest")
    
    parser.add_argument("--symbol", default="BTC/USDT:USDT")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--days", type=int, default=700)
    parser.add_argument("--equity", type=float, default=10000)
    
    # Regime settings
    parser.add_argument("--regime-off", action="store_true", help="Disable regime filter")
    parser.add_argument("--chop-threshold", type=float, default=50.0)
    parser.add_argument("--allow-trending", action="store_true")
    
    parser.add_argument("--output", default="reports")
    parser.add_argument("--verbose", action="store_true")
    
    args = parser.parse_args()
    
    setup_logging("DEBUG" if args.verbose else "INFO")
    
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=args.days)
    
    print("=" * 60)
    print("ANTIGRAVITY REGIME-FILTERED BACKTEST")
    print("=" * 60)
    print(f"Symbol:      {args.symbol}")
    print(f"Period:      {start_date.date()} to {end_date.date()}")
    print("-" * 60)
    print("REGIME SETTINGS:")
    print(f"  Filter:    {'DISABLED' if args.regime_off else 'ENABLED'}")
    print(f"  Chop:      >{args.chop_threshold} = RANGING")
    print(f"  Trending:  {'ALLOWED' if args.allow_trending else 'BLOCKED'}")
    print("=" * 60)
    print()
    
    config = RegimeStrategyConfig(
        symbol=args.symbol,
        timeframe=args.timeframe,
        starting_equity=Decimal(str(args.equity)),
        regime_enabled=not args.regime_off,
        choppiness_threshold=args.chop_threshold,
        allow_trending=args.allow_trending,
    )
    
    engine = RegimeFilterBacktest(config)
    metrics = engine.run(start_date, end_date)
    
    # Report
    report = generate_report(
        metrics=metrics,
        trades=engine.get_trades(),
        equity_curve=engine.get_equity_curve(),
        config={"regime_enabled": config.regime_enabled},
        output_dir=args.output,
    )
    
    print_report(report)
    
    # Regime stats
    regime_stats = engine.get_regime_stats()
    print()
    print("=" * 60)
    print("REGIME DISTRIBUTION")
    print("=" * 60)
    total = sum(regime_stats.values())
    for regime, count in regime_stats.items():
        pct = count / total * 100 if total > 0 else 0
        bar = "█" * int(pct / 2)
        print(f"{regime.value:10} {count:5} ({pct:5.1f}%) {bar}")
    
    # Validation
    print()
    print("=" * 60)
    print("EDGE VALIDATION")
    print("=" * 60)
    
    checks = []
    if 50 <= metrics.total_trades <= 100:
        checks.append(("✓", f"Trades: {metrics.total_trades} (50-100)"))
    else:
        checks.append(("⚠" if metrics.total_trades < 50 else "✗", f"Trades: {metrics.total_trades}"))
    
    if metrics.expectancy >= 0.1:
        checks.append(("✓", f"Expectancy: {metrics.expectancy:.3f}R (>0.1R)"))
    else:
        checks.append(("✗", f"Expectancy: {metrics.expectancy:.3f}R (need >0.1R)"))
    
    if metrics.profit_factor >= 1.2:
        checks.append(("✓", f"PF: {metrics.profit_factor:.2f} (>1.2)"))
    else:
        checks.append(("✗", f"PF: {metrics.profit_factor:.2f} (need >1.2)"))
    
    if metrics.max_drawdown_percent <= 0.15:
        checks.append(("✓", f"DD: {metrics.max_drawdown_percent:.1%} (<15%)"))
    else:
        checks.append(("✗", f"DD: {metrics.max_drawdown_percent:.1%} (need <15%)"))
    
    for icon, msg in checks:
        print(f"{icon} {msg}")
    
    passed = sum(1 for c in checks if c[0] == "✓")
    print()
    if passed == 4:
        print(">>> EDGE VALIDATED - Strategy is legit")
    elif passed >= 3:
        print(">>> EDGE MARGINAL - Close, tune more")
    else:
        print(">>> NO EDGE - Rethink strategy")
    print("=" * 60)


if __name__ == "__main__":
    main()
